# Stage 1 audit

Full review of the seven source, stub, marker and test files listed in
`audit.json` at `7778aa7cda1a4ade0ba204f727521e3b08a396aa`.
All 26 tests pass in ten fresh processes with no skips. Findings require
independent verification before changes. No test is a deletion candidate.

## 1. Uninserted messages retain native allocations

`src/lib.rs:223,458-460` (bug)

po_message_create returns a fresh native pointer with no file owner. Dropping the Python wrapper before insertion leaves no cleanup path. In three blocks of 50,000 discarded messages, resident bytes rose from 7,675,904 to 25,264,128, 42,864,640 and 60,465,152 despite garbage collection. The file control stabilized at 7,675,904 bytes. Verify ownership separately for unattached messages and file-owned handles before changing cleanup.

## 2. Descriptor failures can damage the destination undetected

`tests/test_main.py:237-263` (test gap)

The path starts absent. Only the successful retry is read, masking any previous truncation. Seed a sentinel and verify it after each failure with the descriptor limit restored. Keep the existing error and success checks.

## 3. Two loops copy null-terminated string arrays

`src/lib.rs:186-194,770-784` (duplication)

Domain enumeration and format enumeration both walk to a null pointer and convert each element with required_string. A shared conversion helper could isolate the unsafe traversal while leaving domain caching separate.

## 4. Generic module documentation

`src/lib.rs:822` (boilerplate)

The module docstring only identifies Python and Rust. Describe the gettext bindings and retain the adjacent process-wide state rationale. The docstring is visible through Python help.

## 5. Four flag bindings always return success

`src/lib.rs:684-714` (redundant wrappers)

The obsolete and fuzzy getters and setters wrap infallible conversions or void calls in PyResult. Plain bool and unit returns could preserve the Python interface. Keep the exported functions and verify argument conversion still raises on invalid inputs.

## Other checks

No unconditional passes or fixed sleeps. Subprocess timeouts bound real operations.
No confirmed dead legacy paths. The versioned aliases, sum_as_string and range presence API have compatibility tests.

## Linux memory reproduction

Use the release extension and a 4096-byte page size. Each block discards
its wrappers immediately. RSS includes allocator effects.

```python
from gettextpo import gettextpo as n
import gc
def rss():
    gc.collect()
    return int(open('/proc/self/statm').read().split()[1])*4096
for create in (n.po_file_create,n.po_message_create):
    print(create.__name__,rss())
    for _ in range(3):
        for i in range(50000):
            create()
        print(rss())
```
