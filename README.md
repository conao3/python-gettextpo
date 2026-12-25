<p align="center"><img src="docs/assets/banner.png" alt="gettextpo: Read and edit GNU gettext PO translation files in Python" width="880"></p>
<p align="center"><strong>Read and edit GNU gettext PO translation files in Python</strong></p>
<p align="center"><a href="https://github.com/conao3/python-gettextpo/actions/workflows/CI.yml"><img src="https://github.com/conao3/python-gettextpo/actions/workflows/CI.yml/badge.svg?branch=master" alt="CI"></a> <a href="https://github.com/conao3/python-gettextpo/releases"><img src="https://img.shields.io/github/v/tag/conao3/python-gettextpo" alt="Latest tag"></a> <a href="LICENSE"><img src="https://img.shields.io/github/license/conao3/python-gettextpo" alt="License"></a> <a href="https://github.com/conao3/python-gettextpo/stargazers"><img src="https://img.shields.io/github/stars/conao3/python-gettextpo?style=flat" alt="GitHub stars"></a></p>
<p align="center"><a href="#installation">Installation</a> | <a href="#quick-start">Quick Start</a> | <a href="#api-reference">API Reference</a> | <a href="#license">License</a></p>
<h1>gettextpo</h1>

Python bindings for the GNU gettext PO file library, built with Rust and PyO3.

## Overview

gettextpo provides direct access to libgettextpo, the GNU gettext library for parsing and manipulating PO (Portable Object) translation files. This package enables you to read, write, and programmatically edit PO files with full access to message metadata, comments, and validation.

## Installation

```bash
pip install gettextpo
```

### Build from source

This package requires the gettext development libraries, libclang and a Rust toolchain.

```bash
# Install dependencies (Debian/Ubuntu)
apt-get install libgettextpo-dev libclang-dev

# Install dependencies (macOS)
brew install gettext llvm

# Build and install
pip install maturin
maturin develop
```

## Quick Start

```python
from gettextpo import gettextpo as native
from gettextpo.lib import PoFile, PoHeader

# For a catalog on disk, use PoFile.read("messages.po") or pass a pathlib.Path.
# Otherwise, load UTF-8 catalog text.
po = PoFile.load('msgid "Hello"\nmsgstr "Bonjour"\n')

message = po.find_message("Hello")
if message is not None:
    print(native.po_message_msgstr(message))  # Bonjour

for domain in po.domains():
    raw_header = po.domain_header(domain)
    if raw_header is not None:
        header = PoHeader(raw_header)
        print(header["Content-Type"])
    for message in po.messages(domain):
        print(native.po_message_msgid(message))

if message is not None:
    native.po_message_set_msgstr(message, "Salut")
po.write("messages.po")
```

## Features

- Read and write PO files
- Access and modify message headers
- Iterate over translation messages
- Support for plural forms
- Handle translator and extracted comments
- Track file positions for messages
- Manage obsolete and fuzzy message flags
- Format string validation

## API Reference

### PoFile

- `PoFile.create()` - Create a new empty PO file
- `PoFile.read(filename)` - Read a PO file from disk
- `PoFile.load(contents)` - Load a PO file from a string
- `po.write(filename)` - Write the PO file to disk, or to standard output if `filename` is `"-"`
- `po.domains()` - List all domains in the file
- `po.domain_header(domain=None)` - Get a domain's header, or `None` if it is absent
- `po.messages(domain=None)` - Iterate over messages in the default or named domain
- `po.find_message(msgid, *, context=None, domain=None, include_obsolete=False)` - Find the first exact ID and context match, or return `None`. Omitting context matches only entries without a context; obsolete entries are skipped by default. The returned message can be read or edited using the low-level functions.

### PoHeader

- `PoHeader(header)` - Create a header wrapper
- `header[field]` - Get a header field value; missing fields raise `KeyError`
- `header[field] = value` - Set a header field value; a field name that is empty or contains a colon or newline, or a value that contains a newline, raises `ValueError`
- `header.render()` - Get the header as a string

### Low-level API

Import `gettextpo.gettextpo` for native functions. Use
`po_message_get_range(message)` to read the inclusive numeric bounds as a
`(min, max)` tuple, or `None` if there is no range. Use
`po_message_set_range(message, -1, -1)` to clear a range. Optional metadata
such as message context, previous IDs, unavailable plural forms and file
positions returns `None` when absent. Pass `None` to the context, plural ID and
previous ID setters to clear them. Set a message's ID before inserting or
checking it.

### Errors and diagnostics

- Files that cannot be read or written raise the matching `OSError` subclass, such as `FileNotFoundError`.
- Syntax errors and failed checks are printed to standard error with their location. They do not raise, so reading a malformed catalog returns the entries that could be parsed.
- Strings must be valid UTF-8. Reading a string that is not raises `ValueError`; convert catalogs in other encodings with `msgconv -t UTF-8` first.
- Use a file, its iterators and its messages only on the thread that created them.

## Requirements

- Python 3.12 or later
- libgettextpo (gettext development library)

## Tests

After installing the extension with `maturin develop`, run the checks:

```bash
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
python -m unittest discover -v
```

The tests use local synthetic catalogs and do not require network access.

## Release

Run the Release workflow from `master`:

```bash
gh workflow run release.yml --ref master -f version_bump=patch
```

The run bumps the version in `Cargo.toml`, `Cargo.lock` and `pyproject.toml`, pushes the version commit to `master` together with the annotated tag `v<version>`, builds the wheels and the sdist from that tag, publishes them to PyPI with trusted publishing (environment `pypi`), and creates the GitHub Release.

## License

GPL-3.0-or-later
