"""Unit tests: pdf/pdffile — the pure object-editor functions and the authoring path.

The pure functions are tested directly on bytes; fill_form/add_annotation are
exercised end to end when qpdf is present (the only external dependency).
"""
import pathlib
import re
import shutil
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

import fixtures  # noqa: E402
from pdf import pdffile  # noqa: E402

HAVE_QPDF = shutil.which("qpdf") is not None


class RunCase(unittest.TestCase):
    def test_success(self):
        self.assertEqual(pdffile.run(["echo", "hi"]), (0, "hi\n", ""))

    def test_nonzero(self):
        self.assertEqual(pdffile.run(["false"])[0], 1)

    def test_missing_binary_is_swallowed(self):
        code, out, err = pdffile.run(["definitely-not-a-real-binary-xyz"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertTrue(err)

    def test_have(self):
        self.assertFalse(pdffile.have("definitely-not-a-real-binary-xyz"))


class ParseCase(unittest.TestCase):
    def setUp(self):
        self.data = fixtures.text_pdf()

    def test_parse_object_count(self):
        objects = pdffile.parse_objects(self.data)
        self.assertEqual(sorted(objects), list(range(1, 13)))

    def test_parse_finds_catalog(self):
        objects = pdffile.parse_objects(self.data)
        self.assertIn(b"/Type /Catalog", objects[1])

    def test_trailer_root_and_size(self):
        trailer = pdffile.trailer_dict(self.data)
        self.assertEqual(trailer.get("Root"), "1 0 R")
        self.assertEqual(trailer.get("Size"), "13")

    def test_previous_xref_is_offset(self):
        self.assertGreater(pdffile.previous_xref(self.data), 0)


class FieldCase(unittest.TestCase):
    def setUp(self):
        self.objects = pdffile.parse_objects(fixtures.form_pdf())

    def test_field_names(self):
        self.assertEqual(sorted(pdffile.field_names(self.objects)), ["agree", "full name"])

    def test_text_field_set(self):
        found = pdffile._values_for(self.objects, "full name", "Ada Lovelace")
        self.assertIsNotNone(found)
        self.assertIn(b"Ada Lovelace", found[1])

    def test_checkbox_set_on(self):
        found = pdffile._values_for(self.objects, "agree", "on")
        self.assertIsNotNone(found)
        self.assertIn(b"/AS /Yes", found[1])

    def test_checkbox_set_off(self):
        found = pdffile._values_for(self.objects, "agree", "no")
        self.assertIn(b"/AS /Off", found[1])

    def test_unknown_field_is_none(self):
        self.assertIsNone(pdffile._values_for(self.objects, "nope", "x"))


class StringCase(unittest.TestCase):
    def test_ascii_round_trip(self):
        self.assertEqual(pdffile._decode_pdf_string(pdffile._encode_pdf_string("hi")),
                         "hi")

    def test_unicode_round_trip(self):
        self.assertEqual(pdffile._decode_pdf_string(pdffile._encode_pdf_string("Grüße")),
                         "Grüße")

    def test_parentheses_escaped(self):
        self.assertIn(b"\\(", pdffile._encode_pdf_string("a(b)c"))

    def test_unterminated_paren_left_alone(self):
        self.assertEqual(pdffile._decode_pdf_string(b"(open"), "(open")

    def test_unterminated_angle_left_alone(self):
        self.assertEqual(pdffile._decode_pdf_string(b"<open"), "<open")

    def test_high_byte_uses_hex(self):
        # ord 128 is the first code point that is NOT plain ASCII -> hex form
        self.assertTrue(pdffile._encode_pdf_string("\x80").startswith(b"<"))


class SetKeyCase(unittest.TestCase):
    def test_replace(self):
        self.assertEqual(pdffile._set_key(b"<< /V (old) >>", b"V", b"(new)"),
                         b"<< /V (new) >>")

    def test_insert_when_absent(self):
        self.assertEqual(pdffile._set_key(b"<< /FT /Tx >>", b"V", b"(x)"),
                         b"<< /FT /Tx /V (x) >>")

    def test_indirect_reference_value_is_replaced_whole(self):
        # `/V 7 0 R` is three tokens. Matching one left `/V (x) 0 R`, i.e. a corrupt
        # object that other readers reject.
        self.assertEqual(pdffile._set_key(b"<< /V 7 0 R /FT /Tx >>", b"V", b"(x)"),
                         b"<< /V (x) /FT /Tx >>")

    def test_insert_without_close(self):
        self.assertEqual(pdffile._set_key(b"/FT /Tx", b"V", b"(x)"),
                         b"/FT /Tx /V (x) >>")


class AppendRefCase(unittest.TestCase):
    """_append_ref must ADD to an existing array, never replace it.

    Bug pinned: add_annotation used _set_key, which replaces the whole /Annots
    value, so every annotation already on the page was destroyed (count=1).
    """
    def test_appends_to_existing_array(self):
        body = b"<< /Type /Page /Annots [11 0 R 12 0 R] >>"
        self.assertEqual(pdffile._append_ref(body, b"Annots", b"13 0 R"),
                         b"<< /Type /Page /Annots [11 0 R 12 0 R 13 0 R] >>")

    def test_creates_the_array_when_absent(self):
        self.assertEqual(pdffile._append_ref(b"<< /Type /Page >>", b"Annots", b"13 0 R"),
                         b"<< /Type /Page /Annots [13 0 R] >>")

    def test_empty_existing_array_is_filled(self):
        self.assertEqual(pdffile._append_ref(b"<< /Annots [] >>", b"Annots", b"13 0 R"),
                         b"<< /Annots [13 0 R] >>")

    def test_scalar_indirect_array_is_wrapped_not_replaced(self):
        # /Annots can point at an array held in another object; appending must keep it.
        self.assertEqual(pdffile._append_ref(b"<< /Type /Page /Annots 12 0 R >>",
                                             b"Annots", b"13 0 R"),
                         b"<< /Type /Page /Annots [12 0 R 13 0 R] >>")

    def test_only_the_named_key_is_touched(self):
        # /Annots here is empty while a sibling array must be left intact
        body = b"<< /Kids [3 0 R] /Annots [] >>"
        self.assertEqual(pdffile._append_ref(body, b"Annots", b"13 0 R"),
                         b"<< /Kids [3 0 R] /Annots [13 0 R] >>")


class IncrementalCase(unittest.TestCase):
    """incremental_update is pure — these must not need qpdf (CI has none)."""
    def setUp(self):
        self.base = fixtures.form_pdf()          # a classic-xref PDF, /Size 13

    def test_extra_defaults_to_empty(self):
        # extra is optional; `extra or {}` must yield {} for the None default
        # (the or->and mutant yields None and then `.items()` raises).
        out = pdffile.incremental_update(self.base, {3: b"<< /Type /Page >>"})
        self.assertIn(b"startxref", out)

    def test_size_is_kept_from_the_trailer(self):
        # the trailer's /Size (13) exceeds max(changed)+1, so it must win;
        # the or->and mutant collapses it to max(changed)+1 == 4. Assert on the
        # APPENDED trailer only — the base document's own /Size 13 is still in
        # the bytes, so a whole-output scan would pass on both versions.
        out = pdffile.incremental_update(self.base, {3: b"<< /Type /Page >>"})
        appended = out[out.rfind(b"trailer"):]
        self.assertIn(b"/Size 13", appended)
        self.assertNotIn(b"/Size 4 ", appended)


class NormaliseCase(unittest.TestCase):
    def test_qpdf_failure_is_reported(self):
        # Reach the `code != 0` branch with a stubbed run(), so no qpdf is
        # needed (the ne->eq mutant treats failure as success and returns "").
        saved_have, saved_run = pdffile.have, pdffile.run
        pdffile.have = lambda tool: True
        pdffile.run = lambda cmd: (2, "", "qpdf: boom")
        self.addCleanup(lambda: (setattr(pdffile, "have", saved_have),
                                 setattr(pdffile, "run", saved_run)))
        base, error = pdffile._normalise("ignored.pdf")
        self.assertIsNone(base)
        self.assertIn("boom", error)


class PageObjectCase(unittest.TestCase):
    """_page_object bounds — pure, so they hold in CI where the qpdf path skips."""
    def setUp(self):
        self.objects = pdffile.parse_objects(fixtures.form_pdf())   # one page

    def test_index_zero_is_the_first_page(self):
        # le->lt turns `0 <= 0` into `0 < 0`, dropping the first page.
        self.assertIsNotNone(pdffile._page_object(self.objects, 0))

    def test_index_past_the_end_is_none(self):
        # lt->le turns `idx < len` into `idx <= len`, indexing past the end.
        self.assertIsNone(pdffile._page_object(self.objects, 1))


class PageOrderCase(unittest.TestCase):
    """_page_object must follow the /Kids tree, not the object numbering.

    Bug pinned: pages.sort() ordered by object NUMBER, so a document whose
    /Kids order differs from its object numbers annotated the wrong page.
    """
    def setUp(self):
        self.objects = pdffile.parse_objects(fixtures.two_page_kids_reordered_pdf())

    def test_page_order_is_the_kids_order(self):
        self.assertEqual(pdffile._page_order(self.objects), [5, 3])

    def test_first_page_is_the_lowest_object_only_by_number(self):
        # The FIRST page is object 5 (the /Kids head), NOT object 3 as sorting
        # by object number would claim.
        self.assertEqual(pdffile._page_object(self.objects, 0), 5)

    def test_second_page_is_the_trailing_kid(self):
        self.assertEqual(pdffile._page_object(self.objects, 1), 3)

    def test_falls_back_to_object_order_without_a_tree(self):
        # No catalog /Pages reference -> object order is the best guess.
        objects = {n: b for n, b in self.objects.items() if n != 1}
        self.assertEqual(pdffile._page_order(objects), [3, 5])

    def test_nested_page_tree_is_walked_depth_first(self):
        # /Kids may point at an intermediate /Pages node: page order is the
        # depth-first flattening of the whole tree.
        nested = {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [7 0 R 8 0 R] /Count 2 >>",
            7: b"<< /Type /Pages /Kids [9 0 R] /Count 1 >>",
            8: b"<< /Type /Page /Parent 2 0 R >>",
            9: b"<< /Type /Page /Parent 7 0 R >>",
        }
        self.assertEqual(pdffile._page_order(nested), [9, 8])


@unittest.skipUnless(HAVE_QPDF, "qpdf is required for the authoring path")
class AuthorCase(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="pdf-author-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.src = fixtures.write(self.tmp / "form.pdf", fixtures.form_pdf())

    def test_fill_writes_and_persists(self):
        dest = str(self.tmp / "filled.pdf")
        note = pdffile.fill_form(self.src, {"full name": "Ada", "agree": "on"}, dest)
        self.assertIn("filled 2 field(s)", note)
        base, error = pdffile._normalise(dest)
        self.assertEqual(error, "")
        objects = pdffile.parse_objects(base)
        body = next(b for b in objects.values() if b"/T (full name)" in b)
        self.assertIn(b"Ada", body)

    def test_fill_reports_missing(self):
        note = pdffile.fill_form(self.src, {"full name": "Ada", "ghost": "x"},
                                 str(self.tmp / "f2.pdf"))
        self.assertIn("missing: ghost", note)

    def test_fill_no_match(self):
        note = pdffile.fill_form(self.src, {"ghost": "x"}, str(self.tmp / "f3.pdf"))
        self.assertIn("no matching fields", note)

    def test_add_annotation(self):
        dest = str(self.tmp / "annot.pdf")
        note = pdffile.add_annotation(self.src, 0, (10, 10, 50, 50), "note", dest)
        self.assertIn("Text annotation", note)
        base, _err = pdffile._normalise(dest)
        self.assertIsNotNone(base)
        self.assertIn(b"/Text", base)

    def test_add_annotation_keeps_existing_annotations(self):
        # form_pdf's page carries /Annots with the two form widgets. Adding an
        # annotation must APPEND to that array, not replace it: the old _set_key
        # path dropped both widgets and left the page with a single /Annots entry.
        dest = str(self.tmp / "annot2.pdf")
        pdffile.add_annotation(self.src, 0, (10, 10, 50, 50), "note", dest)
        base, _err = pdffile._normalise(dest)
        self.assertIsNotNone(base)
        objects = pdffile.parse_objects(base or b"")
        page = next(b for b in objects.values()
                    if b"/Type /Page" in b and b"/Annots" in b)
        array = re.search(rb"/Annots\s*\[([^\]]*)\]", page)
        self.assertIsNotNone(array)
        assert array is not None
        refs = re.findall(rb"\d+\s+\d+\s+R", array.group(1))
        self.assertEqual(len(refs), 3, "the two widgets plus the new annotation")
        widgets = [n for n, b in objects.items() if b"/Subtype /Widget" in b]
        texts = [n for n, b in objects.items() if b"/Subtype /Text" in b]
        self.assertEqual(len(widgets), 2, "both existing form widgets survived")
        self.assertEqual(len(texts), 1, "the new annotation is present")

    def test_page_object_out_of_range(self):
        objects = pdffile.parse_objects(fixtures.form_pdf())
        self.assertIsNone(pdffile._page_object(objects, 1))

    def test_annotates_the_first_page_in_kids_order(self):
        # End to end: the annotation must land on the /Kids head — the page whose
        # content is "First page body" — not on the lower-numbered object 3.
        src = fixtures.write(self.tmp / "reordered.pdf",
                             fixtures.two_page_kids_reordered_pdf())
        dest = str(self.tmp / "reordered-annot.pdf")
        pdffile.add_annotation(src, 0, (5, 5, 25, 25), "note", dest)
        base, _err = pdffile._normalise(dest)
        self.assertIsNotNone(base)
        objects = pdffile.parse_objects(base or b"")
        annotated = next(b for b in objects.values()
                         if b"/Type /Page" in b and b"/Annots" in b)
        contents = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", annotated)
        self.assertIsNotNone(contents)
        assert contents is not None
        stream = objects[int(contents.group(1))]
        self.assertIn(b"First page body", stream,
                      "the annotation must be on the page /Kids lists first")

    def test_annotation_bad_page(self):
        note = pdffile.add_annotation(self.src, 99, (0, 0, 1, 1), "x",
                                      str(self.tmp / "a2.pdf"))
        self.assertIn("no page", note)


if __name__ == "__main__":
    unittest.main()
