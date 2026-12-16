from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from gettextpo import gettextpo as native
from gettextpo.lib import PoFile, PoHeader, sum_as_string


CATALOG = r'''msgid ""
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
'''


class PoFileTests(unittest.TestCase):
    def test_native_aliases_and_legacy_python_helper(self):
        self.assertIs(native.po_file_read, native.po_file_read_v3)
        self.assertIs(native.po_file_write, native.po_file_write_v2)
        self.assertIs(native.po_message_check_format, native.po_message_check_format_v2)
        self.assertEqual(sum_as_string(1, 2), "3")

    def test_iteration_exhausts_and_closes_once(self):
        po = PoFile.load(CATALOG)
        domain, = po.domains()
        original_free = native.po_message_iterator_free
        with patch.object(native, "po_message_iterator_free", wraps=original_free) as free:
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
        self.assertEqual(native.po_message_msgstr_plural(plural, 1), "Plusieurs éléments")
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
        native.po_message_set_msgstr(header, "Content-Type: text/plain; charset=UTF-8\n")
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
