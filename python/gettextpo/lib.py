from __future__ import annotations

from collections.abc import Generator
from os import PathLike
from pathlib import Path
from tempfile import TemporaryDirectory

from . import gettextpo
from .gettextpo import sum_as_string

__all__ = ["PoFile", "PoHeader", "sum_as_string"]


class PoFile:
    def __init__(self, po_file: gettextpo.PoFile):
        self._po_file = po_file

    @classmethod
    def create(cls) -> PoFile:
        return cls(gettextpo.po_file_create())

    @classmethod
    def read(cls, filename: str | PathLike[str]) -> PoFile:
        return cls(gettextpo.po_file_read(filename))

    @classmethod
    def load(cls, contents: str) -> PoFile:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "messages.po"
            path.write_bytes(contents.encode("utf-8"))
            return cls.read(path)

    def write(self, filename: str | PathLike[str]) -> None:
        gettextpo.po_file_write(self._po_file, filename)

    def domains(self) -> list[str]:
        return gettextpo.po_file_domains(self._po_file)

    def domain_header(self, domain: str | None = None) -> str | None:
        return gettextpo.po_file_domain_header(self._po_file, domain)

    def messages(
        self, domain: str | None = None
    ) -> Generator[gettextpo.PoMessage, None, None]:
        iterator = gettextpo.po_message_iterator(self._po_file, domain)
        try:
            while (message := gettextpo.po_next_message(iterator)) is not None:
                yield message
        finally:
            gettextpo.po_message_iterator_free(iterator)

    def find_message(
        self,
        msgid: str,
        *,
        context: str | None = None,
        domain: str | None = None,
        include_obsolete: bool = False,
    ) -> gettextpo.PoMessage | None:
        """Return the first message with the exact ID and context, or None."""
        if domain is not None and domain not in self.domains():
            return None
        messages = self.messages(domain)
        try:
            for message in messages:
                if not include_obsolete and gettextpo.po_message_is_obsolete(message):
                    continue
                if (
                    gettextpo.po_message_msgid(message) == msgid
                    and gettextpo.po_message_msgctxt(message) == context
                ):
                    return message
        finally:
            messages.close()
        return None


class PoHeader:
    def __init__(self, header: str):
        self._header = header

    def __getitem__(self, field: str) -> str:
        value = gettextpo.po_header_field(self._header, field)
        if value is None:
            raise KeyError(field)
        return value

    def __setitem__(self, field: str, value: str) -> None:
        self._header = gettextpo.po_header_set_field(self._header, field, value)

    def render(self) -> str:
        return self._header
