<p align="center"><img src="docs/assets/banner.png" alt="gettextpo: Read and edit GNU gettext PO translation files in Python" width="880"></p>
<p align="center"><strong>Read and edit GNU gettext PO translation files in Python</strong></p>
<p align="center"><a href="https://github.com/conao3/python-gettextpo/actions/workflows/CI.yml"><img src="https://github.com/conao3/python-gettextpo/actions/workflows/CI.yml/badge.svg?branch=master" alt="CI"></a> <a href="https://github.com/conao3/python-gettextpo/releases"><img src="https://img.shields.io/github/v/tag/conao3/python-gettextpo" alt="Latest tag"></a> <a href="LICENSE"><img src="https://img.shields.io/github/license/conao3/python-gettextpo" alt="License"></a> <a href="https://github.com/conao3/python-gettextpo/stargazers"><img src="https://img.shields.io/github/stars/conao3/python-gettextpo?style=flat" alt="GitHub stars"></a></p>
<p align="center"><a href="#quick-start">Quick Start</a> | <a href="#api-reference">API Reference</a> | <a href="#building-from-source">Building from Source</a> | <a href="#license">License</a></p>
<h1>gettextpo</h1>

Hand-written parsers for GNU gettext `.po` catalogs often break on multiline strings, plural forms, message contexts, obsolete entries, or format validation rules. `gettextpo` binds directly to GNU's `libgettextpo` via Rust and PyO3, giving Python 3.12+ code faithful reading, programmatic editing, and serialization of PO translation files.

## Quick Start

Install from PyPI (requires Python 3.12 or newer):

```bash
pip install gettextpo
```

Load a PO catalog, update a translation, and write it back to disk:

```python
from gettextpo import gettextpo as native
from gettextpo.lib import PoFile, PoHeader

po = PoFile.load('msgid "Hello"\nmsgstr "Bonjour"\n')
msg = po.find_message("Hello")

print(native.po_message_msgstr(msg))  # Bonjour
native.po_message_set_msgstr(msg, "Salut")
po.write("messages.po")
```

Inspect and update PO headers with `PoHeader`:

```python
header = PoHeader(po.domain_header() or "")
header["Language"] = "fr"
print(header.render())
```

## API Reference

### High-Level Wrapper (`gettextpo.lib`)

- `PoFile.create()` creates an empty PO catalog in memory.
- `PoFile.read(filename)` reads a `.po` file from disk.
- `PoFile.load(contents)` parses a `.po` catalog from a string.
- `po.write(filename)` writes the catalog to a file path, or to stdout when given `"-"`.
- `po.domains()` lists domains present in the catalog.
- `po.domain_header(domain=None)` returns the header string for a domain.
- `po.messages(domain=None)` iterates over messages in a domain.
- `po.find_message(msgid, *, context=None, domain=None, include_obsolete=False)` looks up a message by `msgid` and optional `msgctxt`.
- `PoHeader(header)` provides `header[field]`, `header[field] = value`, and `header.render()`.

### Native Bindings (`gettextpo.gettextpo`)

Low-level functions expose `libgettextpo` primitives directly, including:

- `po_message_msgid`, `po_message_msgstr`, `po_message_set_msgstr`
- `po_message_get_range`, `po_message_set_range`
- `po_message_is_obsolete` and fuzzy flag helpers
- Plural forms, extracted and translator comments, file positions, and format validation

## Building from Source

The extension is built with Rust, PyO3 0.30.1, and `maturin`. Install the system libraries first:

```bash
# Debian / Ubuntu
sudo apt-get install libgettextpo-dev libclang-dev

# macOS
brew install gettext llvm
```

Then compile and install into your active virtual environment:

```bash
pip install maturin
maturin develop
```

## License

Licensed under the [Apache-2.0](LICENSE) license.
