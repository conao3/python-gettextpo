import ctypes
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from gettextpo import gettextpo as native
from gettextpo.lib import PoFile, PoHeader, sum_as_string

CATALOG = r"""msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\n"
"Language: fr\n"
"Plural-Forms: nplurals=2; plural=(n > 1);\n"

#: sample.py:17
msgid "Open"
msgstr "Ouvrir"

#, fuzzy
msgctxt "state"
msgid "Open"
msgstr "Ouvert"

msgid "One item"
msgid_plural "Many items"
msgstr[0] "Un élément"
msgstr[1] "Plusieurs éléments"

#~ msgid "Archived"
#~ msgstr "Archivé"
"""


class PoFileTests(unittest.TestCase):
    def test_native_aliases_and_legacy_python_helper(self):
        self.assertIs(native.po_file_read, native.po_file_read_v3)
        self.assertIs(native.po_file_write, native.po_file_write_v2)
        self.assertIs(native.po_message_check_format, native.po_message_check_format_v2)
        self.assertEqual(sum_as_string(1, 2), "3")

    def test_iteration_exhausts_and_closes_once(self):
        po = PoFile.load(CATALOG)
        (domain,) = po.domains()
        original_free = native.po_message_iterator_free
        with patch.object(
            native, "po_message_iterator_free", wraps=original_free
        ) as free:
            messages = po.messages(domain=domain)
            self.assertEqual(
                [native.po_message_msgid(message) for message in messages],
                ["", "Open", "Open", "One item", "Archived"],
            )
            self.assertEqual(list(messages), [])
            self.assertEqual(free.call_count, 1)

            partial = po.messages()
            self.assertEqual(native.po_message_msgid(next(partial)), "")
            partial.close()
            partial.close()
            self.assertEqual(free.call_count, 2)

    def test_context_lookup_and_obsolete_filter(self):
        po = PoFile.load(CATALOG)
        self.assertEqual(native.po_message_msgstr(po.find_message("Open")), "Ouvrir")
        state = po.find_message("Open", context="state")
        self.assertEqual(native.po_message_msgstr(state), "Ouvert")
        self.assertTrue(native.po_message_is_fuzzy(state))
        self.assertIsNone(po.find_message("Open", context=""))
        self.assertIsNone(po.find_message("Open", context="unknown"))
        self.assertIsNone(po.find_message("Archived"))
        archived = po.find_message("Archived", include_obsolete=True)
        self.assertTrue(native.po_message_is_obsolete(archived))
        before = po.domains()
        self.assertIsNone(po.find_message("Open", domain="unknown"))
        self.assertEqual(po.domains(), before)

    def test_lookup_in_explicit_domain(self):
        file = native.po_file_create()
        for domain, translation in [(None, "Ouvrir"), ("menu", "Affiche")]:
            iterator = native.po_message_iterator(file, domain)
            message = native.po_message_create()
            native.po_message_set_msgid(message, "Open")
            native.po_message_set_msgstr(message, translation)
            native.po_message_insert(iterator, message)
            native.po_message_iterator_free(iterator)
        po = PoFile(file)
        self.assertIn("menu", po.domains())
        self.assertEqual(native.po_message_msgstr(po.find_message("Open")), "Ouvrir")
        self.assertEqual(
            native.po_message_msgstr(po.find_message("Open", domain="menu")), "Affiche"
        )

    def test_file_without_header_and_header_fields(self):
        headerless = PoFile.load('msgid "Hello"\nmsgstr "Bonjour"\n')
        self.assertIsNone(headerless.domain_header())
        self.assertIsNone(headerless.domain_header("unknown"))

        po = PoFile.load(CATALOG)
        header = PoHeader(po.domain_header())
        self.assertEqual(header["Language"], "fr")
        self.assertIsNone(native.po_header_field(header.render(), "Not-Present"))
        with self.assertRaisesRegex(KeyError, "Not-Present"):
            header["Not-Present"]
        header["Language"] = "fr-CA"
        header["X-Project"] = "Traduction"
        self.assertEqual(header["Language"], "fr-CA")
        self.assertEqual(header["X-Project"], "Traduction")

    def test_absent_metadata_and_plural_lookup(self):
        po = PoFile.load(CATALOG)
        singular = po.find_message("Open")
        self.assertIsNone(native.po_message_msgctxt(singular))
        self.assertIsNone(native.po_message_msgid_plural(singular))
        self.assertIsNone(native.po_message_prev_msgctxt(singular))
        self.assertIsNone(native.po_message_prev_msgid(singular))
        self.assertIsNone(native.po_message_prev_msgid_plural(singular))
        self.assertIsNone(native.po_message_msgstr_plural(singular, 0))
        self.assertIsNone(native.po_format_pretty_name("unknown-format"))
        self.assertIn("c-format", native.po_format_list())
        self.assertTrue(native.po_format_pretty_name("c-format"))

        plural = po.find_message("One item")
        self.assertEqual(native.po_message_msgid_plural(plural), "Many items")
        self.assertEqual(native.po_message_msgstr_plural(plural, 0), "Un élément")
        self.assertEqual(
            native.po_message_msgstr_plural(plural, 1), "Plusieurs éléments"
        )
        self.assertIsNone(native.po_message_msgstr_plural(plural, 2))
        self.assertIsNone(native.po_message_msgstr_plural(plural, -1))

    def test_lookup_message_keeps_temporary_catalog_alive(self):
        message = PoFile.load(CATALOG).find_message("Open")
        self.assertIsInstance(message, native.PoMessage)
        self.assertEqual(native.po_message_msgstr(message), "Ouvrir")
        self.assertIsNone(native.po_message_filepos(message, 1))
        position = native.po_message_filepos(message, 0)
        self.assertIsInstance(position, native.PoFilePos)
        native.po_message_remove_filepos(message, 0)
        self.assertIsNone(native.po_message_filepos(message, 0))
        self.assertEqual(native.po_filepos_file(position), "sample.py")
        self.assertEqual(native.po_filepos_start_line(position), 17)

    def test_range_bounds_and_legacy_presence_check(self):
        message = PoFile.load(CATALOG).find_message("One item")
        self.assertIsNone(native.po_message_get_range(message))
        self.assertFalse(native.po_message_is_range(message, min=0, max=0))
        native.po_message_set_range(message, 1, 12)
        self.assertEqual(native.po_message_get_range(message), (1, 12))
        self.assertTrue(native.po_message_is_range(message, min=0, max=0))
        with self.assertRaisesRegex(ValueError, "range"):
            native.po_message_set_range(message, 12, 1)
        self.assertEqual(native.po_message_get_range(message), (1, 12))
        native.po_message_set_range(message, -1, -1)
        self.assertIsNone(native.po_message_get_range(message))

    def test_empty_and_missing_catalogs(self):
        empty = PoFile.create()
        original_domains = empty.domains()
        self.assertEqual(list(empty.messages()), [])
        self.assertIsNone(empty.find_message("absent"))
        self.assertEqual(empty.domains(), original_domains)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing.po"
            with self.assertRaisesRegex(OSError, "missing.po"):
                PoFile.read(path)

    def test_native_write_then_python_path_read(self):
        file = native.po_file_create()
        iterator = native.po_message_iterator(file)
        header = native.po_message_create()
        native.po_message_set_msgid(header, "")
        native.po_message_set_msgstr(
            header, "Content-Type: text/plain; charset=UTF-8\n"
        )
        native.po_message_insert(iterator, header)
        message = native.po_message_create()
        native.po_message_set_msgid(message, "Toast")
        native.po_message_set_msgstr(message, "Pain grillé")
        native.po_message_insert(iterator, message)
        native.po_message_iterator_free(iterator)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.po"
            native.po_file_write(file, str(path))
            native.po_file_free(file)
            reloaded = PoFile.read(path)
            self.assertEqual(
                native.po_message_msgstr(reloaded.find_message("Toast")), "Pain grillé"
            )

    def test_nul_in_python_string_raises_value_error(self):
        po = PoFile.load(CATALOG)
        message = po.find_message("Open")
        with self.assertRaisesRegex(ValueError, "NUL"):
            native.po_message_set_msgstr(message, "A\0B")
        self.assertEqual(native.po_message_msgstr(message), "Ouvrir")


class FileErrorTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def test_write_round_trip_accepts_path_like(self):
        path = self.directory / "catalog.po"
        path.write_text("stale contents that are longer than the catalog" * 100)
        PoFile.load(CATALOG).write(path)
        reloaded = PoFile.read(path)
        self.assertEqual(
            native.po_message_msgstr(reloaded.find_message("Open")), "Ouvrir"
        )
        self.assertNotIn("stale", path.read_text(encoding="utf-8"))

    def test_large_catalog_round_trip(self):
        entries = [f'msgid "id {i}"\nmsgstr "{"x" * 60}"\n' for i in range(5000)]
        path = self.directory / "large.po"
        PoFile.load("\n".join(entries)).write(path)
        self.assertEqual(path.read_text(encoding="utf-8"), "\n".join(entries))

    def test_unwritable_destinations_raise(self):
        po = PoFile.load(CATALOG)
        missing = self.directory / "missing" / "catalog.po"
        with self.assertRaises(FileNotFoundError) as caught:
            po.write(missing)
        self.assertEqual(caught.exception.filename, str(missing))
        with self.assertRaises(IsADirectoryError):
            po.write(self.directory)

    @unittest.skipUnless(Path("/dev/full").exists(), "requires /dev/full")
    def test_full_device_raises(self):
        with self.assertRaisesRegex(OSError, "No space left"):
            PoFile.load(CATALOG).write("/dev/full")

    def test_write_with_exhausted_descriptors_raises_and_keeps_destination(self):
        path = self.directory / "catalog.po"
        script = """
import resource, sys
from gettextpo.lib import PoFile
po = PoFile.load('msgid "Hello"\\nmsgstr "Bonjour"\\n')
first_free = open("/dev/null").fileno()
_, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
for available in range(8):
    resource.setrlimit(resource.RLIMIT_NOFILE, (first_free + available, hard))
    with open(0, closefd=False):
        pass
    try:
        po.write(sys.argv[1])
    except OSError as error:
        assert "Too many open files" in str(error), error
        failures = available + 1
    else:
        break
else:
    sys.exit("never succeeded")
assert failures >= 3, failures
"""
        subprocess.run(
            [sys.executable, "-c", script, str(path)], check=True, timeout=60
        )
        self.assertIn("Bonjour", path.read_text(encoding="utf-8"))

    def test_stdout_stays_open(self):
        script = """
from gettextpo.lib import PoFile
po = PoFile.load('msgid "Hello"\\nmsgstr "Bonjour"\\n')
po.write("-")
po.write("/dev/stdout")
print("done")
"""
        result = subprocess.run(
            [sys.executable, "-c", script],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.stdout.count("Bonjour"), 2)
        self.assertTrue(result.stdout.endswith("done\n"))

    def test_read_errors_have_errno_and_filename(self):
        missing = self.directory / "missing.po"
        with self.assertRaises(FileNotFoundError) as caught:
            PoFile.read(missing)
        self.assertEqual(caught.exception.filename, str(missing))
        with self.assertRaises(IsADirectoryError):
            PoFile.read(self.directory)
        with self.assertRaisesRegex(ValueError, "NUL"):
            PoFile.read("bad\0name.po")
        with self.assertRaisesRegex(ValueError, "NUL"):
            PoFile.create().write("bad\0name.po")

    @unittest.skipUnless(sys.platform == "linux", "requires byte file names")
    def test_undecodable_file_name(self):
        path = self.directory / os.fsdecode(b"\xff.po")
        PoFile.load(CATALOG).write(path)
        self.assertIsNotNone(PoFile.read(path).find_message("Open"))

    def test_closed_file_cannot_be_written(self):
        file = native.po_file_create()
        native.po_file_free(file)
        path = self.directory / "catalog.po"
        with self.assertRaisesRegex(ValueError, "closed"):
            native.po_file_write(file, path)
        self.assertFalse(path.exists())

    def test_diagnostics_include_location(self):
        path = self.directory / "broken.po"
        path.write_text('msgid "a"\nmsgstr "b"\n\ngarbage\n')
        script = (
            "import sys; from gettextpo.lib import PoFile; PoFile.read(sys.argv[1])"
        )
        result = subprocess.run(
            [sys.executable, "-c", script, str(path)],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertIn(f"gettextpo: {path}:4", result.stderr)


class ValidationTests(unittest.TestCase):
    def test_message_without_id_is_rejected(self):
        po = PoFile.load(CATALOG)
        message = native.po_message_create()
        iterator = native.po_message_iterator(po._po_file)
        with self.assertRaisesRegex(ValueError, "no msgid"):
            native.po_message_insert(iterator, message)
        with self.assertRaisesRegex(ValueError, "no msgid"):
            native.po_message_check_all(message, iterator)
        with self.assertRaisesRegex(ValueError, "no msgid"):
            native.po_message_check_format(message)
        native.po_message_set_msgid(message, "New")
        native.po_message_insert(iterator, message)
        self.assertIsNotNone(po.find_message("New"))

    @unittest.skipUnless(
        sys.platform == "linux" and hasattr(ctypes.CDLL(None), "mallinfo2"),
        "requires glibc allocation statistics",
    )
    def test_discarded_messages_release_native_memory(self):
        class MallInfo(ctypes.Structure):
            _fields_ = [
                (name, ctypes.c_size_t)
                for name in (
                    "arena ordblks smblks hblks hblkhd "
                    "usmblks fsmblks uordblks fordblks keepcost"
                ).split()
            ]

        mallinfo2 = ctypes.CDLL(None).mallinfo2
        mallinfo2.restype = MallInfo

        def discard(count):
            for _ in range(count):
                native.po_message_create()
                message = native.po_message_create()
                native.po_message_set_msgctxt(message, "context" * 20)
                native.po_message_set_msgid(message, "Hello")
                native.po_message_set_msgstr(message, "Bonjour")
                native.po_message_set_comments(message, "comment")
                native.po_message_add_filepos(message, "main.c", 1)

        discard(100)
        before = mallinfo2().uordblks
        discard(2000)
        # Leaking even the smallest message would retain over 300 bytes each.
        self.assertLess(mallinfo2().uordblks - before, 100_000)

    def test_new_domain_names_are_validated(self):
        for name in ["a\nb", 'a"b', "a\\b"]:
            with self.subTest(name=name):
                file = native.po_file_create()
                message = native.po_message_create()
                native.po_message_set_msgid(message, "Open")
                domains = native.po_file_domains(file)
                iterator = native.po_message_iterator(file, name)
                with self.assertRaisesRegex(ValueError, "domain names"):
                    native.po_message_insert(iterator, message)
                self.assertEqual(native.po_file_domains(file), domains)
                native.po_message_insert(native.po_message_iterator(file), message)

    def test_header_fields_cannot_inject_lines(self):
        header = PoHeader("Language: fr\n")
        for field, value in [
            ("Language", "fr\rX-Other: 1"),
            ("Language", "fr\nX-Other: 1"),
            ("Language", "fr\r\nX-Other: 1"),
            ("X\rY", "1"),
            ("X\nY", "1"),
            ("X\r\nY", "1"),
            ("X: Y", "1"),
            ("", "1"),
        ]:
            with (
                self.subTest(field=field, value=value),
                self.assertRaisesRegex(ValueError, "header field"),
            ):
                header[field] = value
        self.assertEqual(header.render(), "Language: fr\n")

    def test_header_field_preserves_unicode(self):
        header = PoHeader("Language: fr\n")
        header["X-Project"] = "Café 日本語"
        self.assertEqual(header["X-Project"], "Café 日本語")
        self.assertEqual(header.render(), "Language: fr\nX-Project: Café 日本語\n")

    def test_optional_metadata_can_be_cleared(self):
        message = native.po_message_create()
        for name in [
            "msgctxt",
            "msgid_plural",
            "prev_msgctxt",
            "prev_msgid",
            "prev_msgid_plural",
        ]:
            with self.subTest(name=name):
                getter = getattr(native, f"po_message_{name}")
                setter = getattr(native, f"po_message_set_{name}")
                setter(message, "value")
                self.assertEqual(getter(message), "value")
                setter(message, None)
                self.assertIsNone(getter(message))
