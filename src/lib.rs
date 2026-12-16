use std::{
    cell::{RefCell, RefMut},
    ffi::{CStr, CString},
    io::{self, Write},
    os::{self, raw::c_char},
    ptr,
    rc::Rc,
};

use pyo3::{
    exceptions::{PyOSError, PyOverflowError, PyValueError},
    prelude::*,
};

fn c_string(value: &str) -> PyResult<CString> {
    CString::new(value).map_err(|_| PyValueError::new_err("gettext strings cannot contain NUL"))
}

// The caller must keep the pointed-to C string alive while it is copied.
unsafe fn optional_string(value: *const c_char) -> PyResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    unsafe { CStr::from_ptr(value) }
        .to_str()
        .map(|value| Some(value.to_owned()))
        .map_err(|_| PyValueError::new_err("gettext returned a string that is not UTF-8"))
}

unsafe fn required_string(value: *const c_char) -> PyResult<String> {
    unsafe { optional_string(value) }?
        .ok_or_else(|| PyValueError::new_err("gettext returned no string"))
}

// libgettextpo returns owned, malloc-allocated strings for header edits.
unsafe fn owned_string(value: *mut c_char) -> PyResult<Option<String>> {
    let result = unsafe { optional_string(value) };
    unsafe { libc::free(value.cast()) };
    result
}

unsafe fn log_diagnostic(message: *const c_char) {
    if !message.is_null() {
        let message = unsafe { CStr::from_ptr(message) }.to_string_lossy();
        let _ = writeln!(io::stderr().lock(), "gettextpo: {message}");
    }
}

unsafe extern "C" fn my_xerror_handler(
    _severity: os::raw::c_int,
    _message: gettextpo::po_message_t,
    _filename: *const os::raw::c_char,
    _lineno: usize,
    _column: usize,
    _multiline_p: os::raw::c_int,
    message_text: *const os::raw::c_char,
) {
    unsafe { log_diagnostic(message_text) };
}

unsafe extern "C" fn my_error_handler(
    _severity: os::raw::c_int,
    _message1: gettextpo::po_message_t,
    _filename1: *const os::raw::c_char,
    _lineno1: usize,
    _column1: usize,
    _multiline_p1: os::raw::c_int,
    message_text1: *const os::raw::c_char,
    _message2: gettextpo::po_message_t,
    _filename2: *const os::raw::c_char,
    _lineno2: usize,
    _column2: usize,
    _multiline_p2: os::raw::c_int,
    message_text2: *const os::raw::c_char,
) {
    unsafe {
        log_diagnostic(message_text1);
        log_diagnostic(message_text2);
    }
}

const XERROR_HANDLER: gettextpo::po_xerror_handler = gettextpo::po_xerror_handler {
    xerror: Some(my_xerror_handler),
    xerror2: Some(my_error_handler),
};

/// Formats the sum of two numbers as string.
#[pyfunction]
fn sum_as_string(a: usize, b: usize) -> PyResult<String> {
    a.checked_add(b)
        .map(|sum| sum.to_string())
        .ok_or_else(|| PyOverflowError::new_err("sum is too large"))
}

struct FileHandle {
    raw: gettextpo::po_file_t,
    domains: RefCell<Option<Vec<String>>>,
    domain_creators: RefCell<Vec<gettextpo::po_message_iterator_t>>,
}

impl FileHandle {
    fn new(raw: gettextpo::po_file_t) -> Rc<Self> {
        Rc::new(Self {
            raw,
            domains: RefCell::default(),
            domain_creators: RefCell::default(),
        })
    }

    fn domains(&self) -> PyResult<RefMut<'_, Vec<String>>> {
        let mut domains = self.domains.borrow_mut();
        if domains.is_none() {
            // libgettextpo caches this list. Snapshot the original names
            // and track new domains when messages are inserted.
            let mut current = unsafe { gettextpo::po_file_domains(self.raw) };
            let mut names = Vec::new();
            unsafe {
                while !(*current).is_null() {
                    names.push(required_string(*current)?);
                    current = current.add(1);
                }
            }
            *domains = Some(names);
        }
        Ok(RefMut::map(domains, |domains| domains.as_mut().unwrap()))
    }
}

impl Drop for FileHandle {
    fn drop(&mut self) {
        unsafe {
            gettextpo::po_file_free(self.raw);
            for iterator in self.domain_creators.get_mut().drain(..) {
                gettextpo::po_message_iterator_free(iterator);
            }
        }
    }
}

#[pyclass(unsendable, module = "gettextpo.gettextpo")]
struct PoFile(Option<Rc<FileHandle>>);

impl PoFile {
    fn owner(&self) -> PyResult<&Rc<FileHandle>> {
        self.0
            .as_ref()
            .ok_or_else(|| PyValueError::new_err("PO file is closed"))
    }
}

#[pyclass(unsendable, module = "gettextpo.gettextpo")]
struct PoMessage(gettextpo::po_message_t, Option<Rc<FileHandle>>);

struct IteratorHandle {
    raw: gettextpo::po_message_iterator_t,
    owner: Rc<FileHandle>,
    domain: String,
    created_domain: bool,
}

impl Drop for IteratorHandle {
    fn drop(&mut self) {
        if self.created_domain {
            // libgettextpo can borrow the new domain's name from its creator
            // iterator. Retain that native handle until the file is freed.
            self.owner.domain_creators.borrow_mut().push(self.raw);
        } else {
            unsafe { gettextpo::po_message_iterator_free(self.raw) };
        }
    }
}

#[pyclass(unsendable, module = "gettextpo.gettextpo")]
struct PoMessageIterator(Option<IteratorHandle>);

impl PoMessageIterator {
    fn handle(&self) -> PyResult<&IteratorHandle> {
        self.0
            .as_ref()
            .ok_or_else(|| PyValueError::new_err("PO message iterator is closed"))
    }

    fn handle_mut(&mut self) -> PyResult<&mut IteratorHandle> {
        self.0
            .as_mut()
            .ok_or_else(|| PyValueError::new_err("PO message iterator is closed"))
    }
}

#[pyclass(module = "gettextpo.gettextpo")]
struct PoFilePos(String, usize);

#[pyfunction]
fn po_file_create() -> PoFile {
    PoFile(Some(FileHandle::new(unsafe {
        gettextpo::po_file_create()
    })))
}

#[pyfunction]
fn po_file_read_v3(filename: &str) -> PyResult<PoFile> {
    let c_filename = c_string(filename)?;
    let file = unsafe { gettextpo::po_file_read_v3(c_filename.as_ptr(), &XERROR_HANDLER) };
    if file.is_null() {
        return Err(PyOSError::new_err(format!(
            "Could not read PO file: {filename}"
        )));
    }
    Ok(PoFile(Some(FileHandle::new(file))))
}

#[pyfunction]
fn po_file_write_v2(file: &PoFile, filename: &str) -> PyResult<()> {
    let filename = c_string(filename)?;
    unsafe { gettextpo::po_file_write_v2(file.owner()?.raw, filename.as_ptr(), &XERROR_HANDLER) };
    Ok(())
}

#[pyfunction]
fn po_file_free(file: &mut PoFile) {
    file.0.take();
}

#[pyfunction]
fn po_file_domains(file: &PoFile) -> PyResult<Vec<String>> {
    Ok(file.owner()?.domains()?.clone())
}

#[pyfunction]
#[pyo3(signature = (file, domain=None))]
fn po_file_domain_header(file: &PoFile, domain: Option<&str>) -> PyResult<Option<String>> {
    let domain = domain.map(c_string).transpose()?;
    let domain = domain
        .as_ref()
        .map_or(ptr::null(), |domain| domain.as_ptr());
    unsafe { optional_string(gettextpo::po_file_domain_header(file.owner()?.raw, domain)) }
}

#[pyfunction]
fn po_header_field(header: &str, field: &str) -> PyResult<Option<String>> {
    let header = c_string(header)?;
    let field = c_string(field)?;
    unsafe { owned_string(gettextpo::po_header_field(header.as_ptr(), field.as_ptr())) }
}

#[pyfunction]
fn po_header_set_field(header: &str, field: &str, value: &str) -> PyResult<String> {
    let header = c_string(header)?;
    let field = c_string(field)?;
    let value = c_string(value)?;
    let value = unsafe {
        owned_string(gettextpo::po_header_set_field(
            header.as_ptr(),
            field.as_ptr(),
            value.as_ptr(),
        ))
    }?;
    value.ok_or_else(|| PyValueError::new_err("gettext returned no updated header"))
}

#[pyfunction]
#[pyo3(signature = (file, domain=None))]
fn po_message_iterator(file: &PoFile, domain: Option<&str>) -> PyResult<PoMessageIterator> {
    let owner = file.owner()?.clone();
    let name = domain.map(c_string).transpose()?;
    let raw = unsafe {
        gettextpo::po_message_iterator(
            owner.raw,
            name.as_ref().map_or(ptr::null(), |name| name.as_ptr()),
        )
    };
    Ok(PoMessageIterator(Some(IteratorHandle {
        raw,
        owner,
        domain: domain.unwrap_or("messages").to_owned(),
        created_domain: false,
    })))
}

#[pyfunction]
fn po_message_iterator_free(iterator: &mut PoMessageIterator) {
    iterator.0.take();
}

#[pyfunction]
fn po_next_message(iterator: &PoMessageIterator) -> PyResult<Option<PoMessage>> {
    let handle = iterator.handle()?;
    let message = unsafe { gettextpo::po_next_message(handle.raw) };
    Ok((!message.is_null()).then(|| PoMessage(message, Some(handle.owner.clone()))))
}

#[pyfunction]
fn po_message_insert(iterator: &mut PoMessageIterator, message: &mut PoMessage) -> PyResult<()> {
    let handle = iterator.handle_mut()?;
    if message.1.is_some() {
        return Err(PyValueError::new_err(
            "message already belongs to a PO file",
        ));
    }
    let mut domains = handle.owner.domains()?;
    unsafe { gettextpo::po_message_insert(handle.raw, message.0) };
    if !domains.contains(&handle.domain) {
        domains.push(handle.domain.clone());
        handle.created_domain = true;
    }
    message.1 = Some(handle.owner.clone());
    Ok(())
}

#[pyfunction]
fn po_message_create() -> PoMessage {
    PoMessage(unsafe { gettextpo::po_message_create() }, None)
}

#[pyfunction]
fn po_message_msgctxt(message: &PoMessage) -> PyResult<Option<String>> {
    unsafe {
        let msgctxt = gettextpo::po_message_msgctxt(message.0);
        optional_string(msgctxt)
    }
}

#[pyfunction]
fn po_message_set_msgctxt(message: &PoMessage, msgctxt: &str) -> PyResult<()> {
    unsafe {
        let msgctxt = c_string(msgctxt)?;
        gettextpo::po_message_set_msgctxt(message.0, msgctxt.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_msgid(message: &PoMessage) -> PyResult<String> {
    unsafe {
        let msgid = gettextpo::po_message_msgid(message.0);
        required_string(msgid)
    }
}

#[pyfunction]
fn po_message_set_msgid(message: &PoMessage, msgid: &str) -> PyResult<()> {
    unsafe {
        let msgid = c_string(msgid)?;
        gettextpo::po_message_set_msgid(message.0, msgid.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_msgid_plural(message: &PoMessage) -> PyResult<Option<String>> {
    unsafe {
        let msgid_plural = gettextpo::po_message_msgid_plural(message.0);
        optional_string(msgid_plural)
    }
}

#[pyfunction]
fn po_message_set_msgid_plural(message: &PoMessage, msgid_plural: &str) -> PyResult<()> {
    unsafe {
        let msgid_plural = c_string(msgid_plural)?;
        gettextpo::po_message_set_msgid_plural(message.0, msgid_plural.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_msgstr(message: &PoMessage) -> PyResult<String> {
    unsafe {
        let msgstr = gettextpo::po_message_msgstr(message.0);
        required_string(msgstr)
    }
}

#[pyfunction]
fn po_message_set_msgstr(message: &PoMessage, msgstr: &str) -> PyResult<()> {
    unsafe {
        let msgstr = c_string(msgstr)?;
        gettextpo::po_message_set_msgstr(message.0, msgstr.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_msgstr_plural(message: &PoMessage, index: i32) -> PyResult<Option<String>> {
    unsafe {
        if index < 0 {
            return Ok(None);
        }
        let msgstr = gettextpo::po_message_msgstr_plural(message.0, index);
        optional_string(msgstr)
    }
}

#[pyfunction]
fn po_message_set_msgstr_plural(message: &PoMessage, index: i32, msgstr: &str) -> PyResult<()> {
    if index < 0 {
        return Err(PyValueError::new_err("plural index must be non-negative"));
    }
    unsafe {
        let msgstr = c_string(msgstr)?;
        gettextpo::po_message_set_msgstr_plural(message.0, index, msgstr.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_comments(message: &PoMessage) -> PyResult<String> {
    unsafe {
        let comments = gettextpo::po_message_comments(message.0);
        required_string(comments)
    }
}

#[pyfunction]
fn po_message_set_comments(message: &PoMessage, comments: &str) -> PyResult<()> {
    unsafe {
        let comments = c_string(comments)?;
        gettextpo::po_message_set_comments(message.0, comments.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_extracted_comments(message: &PoMessage) -> PyResult<String> {
    unsafe {
        let comments = gettextpo::po_message_extracted_comments(message.0);
        required_string(comments)
    }
}

#[pyfunction]
fn po_message_set_extracted_comments(message: &PoMessage, comments: &str) -> PyResult<()> {
    unsafe {
        let comments = c_string(comments)?;
        gettextpo::po_message_set_extracted_comments(message.0, comments.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_filepos(message: &PoMessage, i: i32) -> PyResult<Option<PoFilePos>> {
    if i < 0 {
        return Ok(None);
    }
    unsafe {
        let filepos = gettextpo::po_message_filepos(message.0, i);
        if filepos.is_null() {
            return Ok(None);
        }
        Ok(Some(PoFilePos(
            required_string(gettextpo::po_filepos_file(filepos))?,
            gettextpo::po_filepos_start_line(filepos),
        )))
    }
}

#[pyfunction]
fn po_message_remove_filepos(message: &PoMessage, i: i32) -> PyResult<()> {
    if i < 0 {
        return Err(PyValueError::new_err(
            "file position index must be non-negative",
        ));
    }
    unsafe {
        gettextpo::po_message_remove_filepos(message.0, i);
    }
    Ok(())
}

#[pyfunction]
fn po_message_add_filepos(message: &PoMessage, file: &str, start_line: usize) -> PyResult<()> {
    unsafe {
        let file = c_string(file)?;
        gettextpo::po_message_add_filepos(message.0, file.as_ptr(), start_line);
    }
    Ok(())
}

#[pyfunction]
fn po_message_prev_msgctxt(message: &PoMessage) -> PyResult<Option<String>> {
    unsafe {
        let prev_msgctxt = gettextpo::po_message_prev_msgctxt(message.0);
        optional_string(prev_msgctxt)
    }
}

#[pyfunction]
fn po_message_set_prev_msgctxt(message: &PoMessage, prev_msgctxt: &str) -> PyResult<()> {
    unsafe {
        let prev_msgctxt = c_string(prev_msgctxt)?;
        gettextpo::po_message_set_prev_msgctxt(message.0, prev_msgctxt.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_prev_msgid(message: &PoMessage) -> PyResult<Option<String>> {
    unsafe {
        let prev_msgid = gettextpo::po_message_prev_msgid(message.0);
        optional_string(prev_msgid)
    }
}

#[pyfunction]
fn po_message_set_prev_msgid(message: &PoMessage, prev_msgid: &str) -> PyResult<()> {
    unsafe {
        let prev_msgid = c_string(prev_msgid)?;
        gettextpo::po_message_set_prev_msgid(message.0, prev_msgid.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_prev_msgid_plural(message: &PoMessage) -> PyResult<Option<String>> {
    unsafe {
        let prev_msgid_plural = gettextpo::po_message_prev_msgid_plural(message.0);
        optional_string(prev_msgid_plural)
    }
}

#[pyfunction]
fn po_message_set_prev_msgid_plural(message: &PoMessage, prev_msgid_plural: &str) -> PyResult<()> {
    unsafe {
        let prev_msgid_plural = c_string(prev_msgid_plural)?;
        gettextpo::po_message_set_prev_msgid_plural(message.0, prev_msgid_plural.as_ptr());
    }
    Ok(())
}

#[pyfunction]
fn po_message_is_obsolete(message: &PoMessage) -> PyResult<bool> {
    unsafe {
        let obsolete = gettextpo::po_message_is_obsolete(message.0);
        Ok(obsolete != 0)
    }
}

#[pyfunction]
fn po_message_set_obsolete(message: &PoMessage, obsolete: bool) -> PyResult<()> {
    unsafe {
        gettextpo::po_message_set_obsolete(message.0, obsolete as i32);
    }
    Ok(())
}

#[pyfunction]
fn po_message_is_fuzzy(message: &PoMessage) -> PyResult<bool> {
    unsafe {
        let fuzzy = gettextpo::po_message_is_fuzzy(message.0);
        Ok(fuzzy != 0)
    }
}

#[pyfunction]
fn po_message_set_fuzzy(message: &PoMessage, fuzzy: bool) -> PyResult<()> {
    unsafe {
        gettextpo::po_message_set_fuzzy(message.0, fuzzy as i32);
    }
    Ok(())
}

#[pyfunction]
fn po_message_is_format(message: &PoMessage, format_type: &str) -> PyResult<bool> {
    unsafe {
        let format_type = c_string(format_type)?;
        let format = gettextpo::po_message_is_format(message.0, format_type.as_ptr());
        Ok(format != 0)
    }
}

#[pyfunction]
fn po_message_set_format(message: &PoMessage, format_type: &str, value: bool) -> PyResult<()> {
    unsafe {
        let format_type = c_string(format_type)?;
        gettextpo::po_message_set_format(message.0, format_type.as_ptr(), value as i32);
    }
    Ok(())
}

#[pyfunction]
fn po_message_get_range(message: &PoMessage) -> Option<(i32, i32)> {
    let (mut minimum, mut maximum) = (0, 0);
    let has_range =
        unsafe { gettextpo::po_message_is_range(message.0, &mut minimum, &mut maximum) };
    (has_range != 0).then_some((minimum, maximum))
}

#[pyfunction]
fn po_message_is_range(message: &PoMessage, min: i32, max: i32) -> bool {
    // Preserve the historical arguments; the C function writes output bounds.
    let _ = (min, max);
    po_message_get_range(message).is_some()
}

#[pyfunction]
fn po_message_set_range(message: &PoMessage, min: i32, max: i32) -> PyResult<()> {
    if !(min == -1 && max == -1 || min >= 0 && min < max) {
        return Err(PyValueError::new_err(
            "range requires 0 <= min < max, or (-1, -1) to clear it",
        ));
    }
    unsafe { gettextpo::po_message_set_range(message.0, min, max) };
    Ok(())
}

#[pyfunction]
fn po_filepos_file(filepos: &PoFilePos) -> &str {
    &filepos.0
}

#[pyfunction]
fn po_filepos_start_line(filepos: &PoFilePos) -> usize {
    filepos.1
}

#[pyfunction]
fn po_format_list() -> PyResult<Vec<String>> {
    unsafe {
        let list = gettextpo::po_format_list();
        let mut result = Vec::new();
        let mut i = 0;
        loop {
            let item = *list.offset(i);
            if item.is_null() {
                break;
            }
            result.push(required_string(item)?);
            i += 1;
        }
        Ok(result)
    }
}

#[pyfunction]
fn po_format_pretty_name(format_type: &str) -> PyResult<Option<String>> {
    unsafe {
        let format_type = c_string(format_type)?;
        let pretty_name = gettextpo::po_format_pretty_name(format_type.as_ptr());
        optional_string(pretty_name)
    }
}

#[pyfunction]
fn po_file_check_all(file: &PoFile) -> PyResult<()> {
    unsafe {
        gettextpo::po_file_check_all(file.owner()?.raw, &XERROR_HANDLER);
    }
    Ok(())
}

#[pyfunction]
fn po_message_check_all(message: &PoMessage, iterator: &PoMessageIterator) -> PyResult<()> {
    unsafe {
        gettextpo::po_message_check_all(message.0, iterator.handle()?.raw, &XERROR_HANDLER);
    }
    Ok(())
}

#[pyfunction]
fn po_message_check_format_v2(message: &PoMessage) -> PyResult<()> {
    unsafe {
        gettextpo::po_message_check_format_v2(message.0, &XERROR_HANDLER);
    }
    Ok(())
}

/// A Python module implemented in Rust.
#[pymodule]
#[pyo3(name = "gettextpo")]
fn gettextpo_(_py: Python<'_>, m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(sum_as_string, m)?)?;

    m.add_class::<PoFile>()?;
    m.add_class::<PoMessage>()?;
    m.add_class::<PoMessageIterator>()?;
    m.add_class::<PoFilePos>()?;

    m.add_function(wrap_pyfunction!(po_file_create, m)?)?;
    m.add_function(wrap_pyfunction!(po_file_read_v3, m)?)?;
    m.add_function(wrap_pyfunction!(po_file_write_v2, m)?)?;
    m.add_function(wrap_pyfunction!(po_file_free, m)?)?;
    m.add_function(wrap_pyfunction!(po_file_domains, m)?)?;
    m.add_function(wrap_pyfunction!(po_file_domain_header, m)?)?;
    m.add_function(wrap_pyfunction!(po_header_field, m)?)?;
    m.add_function(wrap_pyfunction!(po_header_set_field, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_iterator, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_iterator_free, m)?)?;
    m.add_function(wrap_pyfunction!(po_next_message, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_insert, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_create, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_msgctxt, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_msgctxt, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_msgid, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_msgid, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_msgid_plural, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_msgid_plural, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_msgstr, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_msgstr, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_msgstr_plural, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_msgstr_plural, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_comments, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_comments, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_extracted_comments, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_extracted_comments, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_filepos, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_remove_filepos, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_add_filepos, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_prev_msgctxt, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_prev_msgctxt, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_prev_msgid, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_prev_msgid, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_prev_msgid_plural, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_prev_msgid_plural, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_is_obsolete, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_obsolete, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_is_fuzzy, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_fuzzy, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_is_format, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_format, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_is_range, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_get_range, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_set_range, m)?)?;
    m.add_function(wrap_pyfunction!(po_filepos_file, m)?)?;
    m.add_function(wrap_pyfunction!(po_filepos_start_line, m)?)?;
    m.add_function(wrap_pyfunction!(po_format_list, m)?)?;
    m.add_function(wrap_pyfunction!(po_format_pretty_name, m)?)?;
    m.add_function(wrap_pyfunction!(po_file_check_all, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_check_all, m)?)?;
    m.add_function(wrap_pyfunction!(po_message_check_format_v2, m)?)?;

    m.add("po_file_read", m.getattr("po_file_read_v3")?)?;
    m.add("po_file_write", m.getattr("po_file_write_v2")?)?;
    m.add(
        "po_message_check_format",
        m.getattr("po_message_check_format_v2")?,
    )?;
    Ok(())
}
