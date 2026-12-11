from io import BytesIO
import base64
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from zipfile import ZIP_DEFLATED, ZipFile
import xml.etree.ElementTree as ET

import clean_subs
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/"
    "l6NqSAAAAABJRU5ErkJggg=="
)


def _shade_paragraph(paragraph, fill: str) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)


def _highlight_run(run, value: str) -> None:
    r_pr = run._r.get_or_add_rPr()
    highlight = OxmlElement("w:highlight")
    highlight.set(qn("w:val"), value)
    r_pr.append(highlight)


class CleanSubsCliTest(unittest.TestCase):
    def test_clean_subs_wrapper_uses_home_word_venv(self):
        wrapper_path = Path(__file__).resolve().parents[1] / "clean-subs"
        wrapper = wrapper_path.read_text(encoding="utf-8")

        self.assertIn('"$HOME/python/word/.venv/bin/python"', wrapper)
        self.assertIn('"$HOME/python/subs-tools/clean_subs.py"', wrapper)
        self.assertNotIn('"$ROOT/.venv/bin/python"', wrapper)

    def test_resolve_input_paths_uses_current_directory_docx_when_empty(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            first = tmp_path / "a.docx"
            second = tmp_path / "b.docx"
            ignored = tmp_path / "notes.txt"
            first.touch()
            second.touch()
            ignored.touch()

            with mock.patch("clean_subs.Path.cwd", return_value=tmp_path):
                self.assertEqual(
                    clean_subs._resolve_input_paths([]),
                    [first, second],
                )

    def test_resolve_input_paths_keeps_explicit_files(self):
        self.assertEqual(
            clean_subs._resolve_input_paths(["one.docx", "two.docx"]),
            [Path("one.docx"), Path("two.docx")],
        )

    def test_remove_sources_preserves_shaded_paragraphs(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("keep this line")
            shaded = doc.add_paragraph("keep this marked line")
            _shade_paragraph(shaded, "FF0000")
            doc.add_paragraph("keep this too")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            cleaned_text = "\n".join(
                paragraph.text for paragraph in Document(output_path).paragraphs
            )
            self.assertIn("keep this line", cleaned_text)
            self.assertIn("keep this marked line", cleaned_text)
            self.assertIn("keep this too", cleaned_text)

    def test_remove_sources_strips_highlight_and_shading_formatting(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            summary = doc.add_paragraph()
            summary_run = summary.add_run("(1)04:10-06:52 (2m42s)")
            _highlight_run(summary_run, "yellow")
            doc.add_paragraph("字幕：")
            shaded = doc.add_paragraph("keep shaded text")
            _shade_paragraph(shaded, "FF0000")
            highlighted = doc.add_paragraph()
            run = highlighted.add_run("keep highlighted text")
            _highlight_run(run, "yellow")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            output_doc = Document(output_path)
            cleaned_text = "\n".join(paragraph.text for paragraph in output_doc.paragraphs)
            self.assertIn("(1)04:10-06:52 (2m42s)", cleaned_text)
            self.assertIn("keep shaded text", cleaned_text)
            self.assertIn("keep highlighted text", cleaned_text)
            self.assertTrue(output_doc.paragraphs[0]._p.findall(".//w:highlight", {"w": clean_subs.WORD_NAMESPACE}))
            self.assertFalse(output_doc.paragraphs[2]._p.findall(".//w:shd", {"w": clean_subs.WORD_NAMESPACE}))
            self.assertFalse(output_doc.paragraphs[2]._p.findall(".//w:highlight", {"w": clean_subs.WORD_NAMESPACE}))
            self.assertFalse(output_doc.paragraphs[3]._p.findall(".//w:shd", {"w": clean_subs.WORD_NAMESPACE}))
            self.assertTrue(output_doc.paragraphs[3]._p.findall(".//w:highlight", {"w": clean_subs.WORD_NAMESPACE}))

    def test_remove_sources_strips_intro_marking_formatting(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            summary = doc.add_paragraph()
            summary_run = summary.add_run("(1)04:10-06:52 (2m42s)")
            _highlight_run(summary_run, "yellow")
            doc.add_paragraph("簡介：")
            shaded = doc.add_paragraph("keep intro shaded text")
            _shade_paragraph(shaded, "FF0000")
            highlighted = doc.add_paragraph()
            run = highlighted.add_run("keep intro highlighted text")
            _highlight_run(run, "yellow")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            output_doc = Document(output_path)
            cleaned_text = "\n".join(paragraph.text for paragraph in output_doc.paragraphs)
            self.assertIn("(1)04:10-06:52 (2m42s)", cleaned_text)
            self.assertIn("keep intro shaded text", cleaned_text)
            self.assertIn("keep intro highlighted text", cleaned_text)
            self.assertTrue(output_doc.paragraphs[0]._p.findall(".//w:highlight", {"w": clean_subs.WORD_NAMESPACE}))
            self.assertFalse(output_doc.paragraphs[2]._p.findall(".//w:shd", {"w": clean_subs.WORD_NAMESPACE}))
            self.assertFalse(output_doc.paragraphs[2]._p.findall(".//w:highlight", {"w": clean_subs.WORD_NAMESPACE}))
            self.assertFalse(output_doc.paragraphs[3]._p.findall(".//w:shd", {"w": clean_subs.WORD_NAMESPACE}))
            self.assertTrue(output_doc.paragraphs[3]._p.findall(".//w:highlight", {"w": clean_subs.WORD_NAMESPACE}))

    def test_remove_sources_strips_chatgpt_image_credit_and_collapses_blanks(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("Before")
            doc.add_paragraph("")
            doc.add_paragraph("Image created with ChatGPT.")
            doc.add_paragraph("")
            doc.add_paragraph("")
            doc.add_paragraph("After")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            texts = [paragraph.text for paragraph in Document(output_path).paragraphs]
            self.assertNotIn("Image created with ChatGPT.", texts)
            self.assertEqual(texts, ["Before", "", "After"])

    def test_remove_sources_preserves_chatgpt_credit_under_image_and_strips_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            input_path = tmp_path / "input.docx"
            output_path = tmp_path / "output.docx"
            image_path = tmp_path / "image.png"
            image_path.write_bytes(PNG_BYTES)
            doc = Document()
            doc.add_paragraph("Before")
            doc.add_picture(str(image_path))
            doc.add_paragraph("Image created with ChatGPT.")
            doc.add_paragraph("")
            doc.add_paragraph("Image created with ChatGPT.")
            doc.add_paragraph("字幕：")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            paragraphs = Document(output_path).paragraphs
            texts = [paragraph.text for paragraph in paragraphs]
            self.assertEqual(texts.count("Image created with ChatGPT."), 1)
            credit_index = texts.index("Image created with ChatGPT.")
            self.assertTrue(paragraphs[credit_index - 1]._p.findall(".//w:drawing", {"w": clean_subs.WORD_NAMESPACE}))

    def test_remove_sources_strips_orphan_image_number_with_stray_credit(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            input_path = tmp_path / "input.docx"
            output_path = tmp_path / "output.docx"
            image_path = tmp_path / "image.png"
            image_path.write_bytes(PNG_BYTES)
            doc = Document()
            doc.add_paragraph("1.")
            doc.add_paragraph("")
            doc.add_paragraph("Image created with ChatGPT.")
            doc.add_paragraph("")
            doc.add_paragraph("2.")
            doc.add_picture(str(image_path))
            doc.add_paragraph("Image created with ChatGPT.")
            doc.add_paragraph("字幕：")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            texts = [paragraph.text for paragraph in Document(output_path).paragraphs]
            self.assertNotIn("1.", texts)
            self.assertIn("2.", texts)
            self.assertEqual(texts.count("Image created with ChatGPT."), 1)

    def test_remove_sources_strips_empty_thumbnail_number_section(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("選圖：")
            doc.add_paragraph("1")
            doc.add_paragraph("")
            doc.add_paragraph("2")
            doc.add_paragraph("")
            doc.add_paragraph("字幕：")
            doc.add_paragraph("00:00:01:00\t00:00:02:00\t中文")
            doc.add_paragraph("English line.")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            texts = [paragraph.text for paragraph in Document(output_path).paragraphs]
            self.assertEqual(
                texts,
                [
                    "選圖：",
                    "字幕：",
                    "00:00:01:00\t00:00:02:00\t中文",
                    "English line.",
                ],
            )

    def test_remove_sources_strips_thumbnail_number_before_image(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            input_path = tmp_path / "input.docx"
            output_path = tmp_path / "output.docx"
            image_path = tmp_path / "image.png"
            image_path.write_bytes(PNG_BYTES)
            doc = Document()
            doc.add_paragraph("選圖：")
            doc.add_paragraph("")
            doc.add_paragraph("2.")
            doc.add_paragraph("")
            doc.add_picture(str(image_path))
            doc.add_paragraph("Image created with ChatGPT.")
            doc.add_paragraph("")
            doc.add_paragraph("字幕：")
            doc.add_paragraph("00:00:01:00\t00:00:02:00\t中文")
            doc.add_paragraph("English line.")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            paragraphs = Document(output_path).paragraphs
            texts = [paragraph.text for paragraph in paragraphs]
            self.assertNotIn("2.", texts)
            self.assertIn("Image created with ChatGPT.", texts)
            self.assertTrue(
                any(
                    paragraph._p.findall(".//w:drawing", {"w": clean_subs.WORD_NAMESPACE})
                    for paragraph in paragraphs
                )
            )

    def test_remove_sources_preserves_vml_thumbnail(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("選圖：")
            doc.add_paragraph("3.")
            image_paragraph = doc.add_paragraph()
            image_run = image_paragraph.add_run()
            image_run._r.append(OxmlElement("w:pict"))
            doc.add_paragraph("字幕：")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            paragraphs = Document(output_path).paragraphs
            self.assertTrue(
                any(
                    paragraph._p.findall(".//w:pict", {"w": clean_subs.WORD_NAMESPACE})
                    for paragraph in paragraphs
                )
            )

    def test_remove_sources_keeps_blank_before_thumbnail_label_after_source_removal(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("閱讀一本書，真的能帶來改變嗎？")
            doc.add_paragraph("")
            source = doc.add_paragraph("Source reference")
            source.paragraph_format.left_indent = Pt(24)
            doc.add_paragraph("")
            doc.add_paragraph("選圖：")
            doc.add_paragraph("字幕：")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            texts = [paragraph.text for paragraph in Document(output_path).paragraphs]
            self.assertEqual(
                texts,
                [
                    "閱讀一本書，真的能帶來改變嗎？",
                    "",
                    "選圖：",
                    "字幕：",
                ],
            )

    def test_remove_sources_keeps_blank_after_range_heading_in_subtitles(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("字幕：")
            doc.add_paragraph("07:56-09:40 (1分44秒) 小腿滾一滾 肩頸腰背都放鬆")
            doc.add_paragraph("")
            doc.add_paragraph(
                "00:07:56:22\t00:08:00:12\t再來我們也可以使用按摩小腿"
            )
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            texts = [paragraph.text for paragraph in Document(output_path).paragraphs]
            self.assertEqual(
                texts,
                [
                    "字幕：",
                    "07:56-09:40 (1分44秒) 小腿滾一滾 肩頸腰背都放鬆",
                    "",
                    "00:07:56:22\t00:08:00:12\t再來我們也可以使用按摩小腿",
                ],
            )

    def test_remove_sources_strips_editor_color_legend_before_subtitles(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            input_path = tmp_path / "input.docx"
            output_path = tmp_path / "output.docx"
            image_path = tmp_path / "image.png"
            image_path.write_bytes(PNG_BYTES)
            doc = Document()
            doc.add_picture(str(image_path))
            doc.add_paragraph("Image created with ChatGPT.")
            doc.add_paragraph("")
            heading = doc.add_paragraph("顏色的意義")
            heading.add_run(":")
            doc.add_paragraph("太長讀不完")
            doc.add_paragraph("不貼切或不通順")
            doc.add_paragraph("參考資料沒貼好")
            doc.add_paragraph("誤譯")
            doc.add_paragraph("")
            doc.add_paragraph("字幕：")
            doc.add_paragraph("00:00:01:00\t00:00:02:00\t中文")
            doc.add_paragraph("English line.")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            texts = [paragraph.text for paragraph in Document(output_path).paragraphs]
            self.assertIn("Image created with ChatGPT.", texts)
            self.assertNotIn("顏色的意義:", texts)
            self.assertNotIn("太長讀不完", texts)
            self.assertNotIn("不貼切或不通順", texts)
            self.assertNotIn("參考資料沒貼好", texts)
            self.assertNotIn("誤譯", texts)
            self.assertIn("字幕：", texts)

    def test_remove_sources_strips_partial_editor_color_legend(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("顏色的意義")
            doc.add_paragraph("太長讀不完")
            doc.add_paragraph("不貼切或不通順")
            doc.add_paragraph("太簡略或漏翻")
            doc.add_paragraph("誤譯")
            doc.add_paragraph("")
            doc.add_paragraph("字幕：")
            doc.add_paragraph("00:00:01:00\t00:00:02:00\t中文")
            doc.add_paragraph("English line.")
            doc.save(input_path)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            texts = [paragraph.text for paragraph in Document(output_path).paragraphs]
            self.assertNotIn("顏色的意義", texts)
            self.assertNotIn("太長讀不完", texts)
            self.assertNotIn("不貼切或不通順", texts)
            self.assertNotIn("太簡略或漏翻", texts)
            self.assertNotIn("誤譯", texts)
            self.assertIn("字幕：", texts)

    def test_repair_missing_use_local_dpi_namespace(self):
        broken_xml = (
            b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            b"<w:body><w:p><w:r><w:drawing><ns6:useLocalDpi val=\"0\"/>"
            b"</w:drawing></w:r></w:p></w:body></w:document>"
        )

        repaired_xml = clean_subs._repair_word_xml_namespaces(broken_xml)

        self.assertIn(b'xmlns:ns6="http://schemas.microsoft.com/office/drawing/2010/main"', repaired_xml)

    def test_normalize_preserves_repaired_use_local_dpi_namespace(self):
        original_xml = (
            b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            b"<w:body/></w:document>"
        )
        cleaned_xml = (
            b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            b'xmlns:ns6="http://schemas.microsoft.com/office/drawing/2010/main">'
            b"<w:body><ns6:useLocalDpi val=\"0\"/></w:body></w:document>"
        )

        normalized_xml = clean_subs._normalize_xml_part_against_original(
            cleaned_xml,
            original_xml,
        )

        self.assertIn(b'xmlns:ns6="http://schemas.microsoft.com/office/drawing/2010/main"', normalized_xml)

    def test_normalize_document_xml_with_declaration_keeps_valid_root(self):
        original_xml = (
            b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            b'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            b'mc:Ignorable="w14 w15">'
            b"<w:body/></w:document>"
        )
        cleaned_xml = (
            b"<?xml version='1.0' encoding='utf-8'?>\n"
            b'<ns0:document xmlns:ns0="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            b'xmlns:ns2="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            b'xmlns:ns3="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
            b'<ns0:body><ns0:p><ns0:hyperlink ns2:id="rId9"/></ns0:p></ns0:body>'
            b'<ns3:inline/>'
            b"</ns0:document>"
        )

        normalized_xml = clean_subs._normalize_xml_part_against_original(
            cleaned_xml,
            original_xml,
        )

        self.assertNotIn(b'">dy"', normalized_xml)
        self.assertNotIn(b">org/", normalized_xml)
        self.assertRegex(normalized_xml, rb">\s*<w:body>")
        self.assertNotIn(b"ns2:id", normalized_xml)
        self.assertIn(b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"', normalized_xml)
        self.assertIn(b"r:id", normalized_xml)
        self.assertIn(b'xmlns:ns3="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"', normalized_xml)
        ET.fromstring(normalized_xml)

    def test_remove_sources_disables_track_revisions_in_settings_xml(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("keep this line")
            doc.save(input_path)

            with ZipFile(input_path, "r") as docx:
                entries = [(info, docx.read(info.filename)) for info in docx.infolist()]
            with ZipFile(input_path, "w", compression=ZIP_DEFLATED) as docx:
                for info, data in entries:
                    if info.filename == "word/settings.xml":
                        data = data.replace(
                            b"<w:defaultTabStop",
                            b"<w:trackRevisions/><w:defaultTabStop",
                            1,
                        )
                    docx.writestr(info, data)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            with ZipFile(output_path, "r") as docx:
                settings_xml = docx.read("word/settings.xml")
            root = ET.fromstring(settings_xml)
            ns = {"w": clean_subs.WORD_NAMESPACE}
            self.assertEqual(root.findall(".//w:trackRevisions", ns), [])
            self.assertTrue(root.findall(".//w:defaultTabStop", ns))

    def test_remove_sources_accepts_inserted_and_deleted_text_in_output(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("placeholder")
            doc.save(input_path)

            ns = {"w": clean_subs.WORD_NAMESPACE}
            with ZipFile(input_path, "r") as zin:
                entries = [(info, zin.read(info.filename)) for info in zin.infolist()]
                document_xml = zin.read("word/document.xml")

            root = ET.fromstring(document_xml)
            paragraph = root.find(".//w:body/w:p", ns)
            for child in list(paragraph):
                paragraph.remove(child)
            inserted = ET.SubElement(paragraph, f"{{{clean_subs.WORD_NAMESPACE}}}ins")
            inserted_run = ET.SubElement(inserted, f"{{{clean_subs.WORD_NAMESPACE}}}r")
            inserted_text = ET.SubElement(inserted_run, f"{{{clean_subs.WORD_NAMESPACE}}}t")
            inserted_text.text = "accepted"
            deleted = ET.SubElement(paragraph, f"{{{clean_subs.WORD_NAMESPACE}}}del")
            deleted_run = ET.SubElement(deleted, f"{{{clean_subs.WORD_NAMESPACE}}}r")
            deleted_text = ET.SubElement(deleted_run, f"{{{clean_subs.WORD_NAMESPACE}}}delText")
            deleted_text.text = "deleted"

            updated_document_xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            with ZipFile(input_path, "w", compression=ZIP_DEFLATED) as zout:
                for info, data in entries:
                    if info.filename == "word/document.xml":
                        data = updated_document_xml
                    zout.writestr(info, data)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            text = "\n".join(paragraph.text for paragraph in Document(output_path).paragraphs)
            self.assertIn("accepted", text)
            self.assertNotIn("deleted", text)
            with ZipFile(output_path, "r") as docx:
                document_xml = docx.read("word/document.xml")
            self.assertNotIn(b"<w:ins", document_xml)
            self.assertNotIn(b"<w:del", document_xml)

    def test_remove_sources_keeps_inserted_text_inside_content_control(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "input.docx"
            output_path = Path(tmp_dir) / "output.docx"
            doc = Document()
            doc.add_paragraph("字幕：")
            doc.add_paragraph("placeholder")
            doc.save(input_path)

            ns = {"w": clean_subs.WORD_NAMESPACE}
            with ZipFile(input_path, "r") as zin:
                entries = [(info, zin.read(info.filename)) for info in zin.infolist()]
                root = ET.fromstring(zin.read("word/document.xml"))

            paragraph = root.findall(".//w:body/w:p", ns)[1]
            for child in list(paragraph):
                paragraph.remove(child)
            control = ET.SubElement(paragraph, f"{{{clean_subs.WORD_NAMESPACE}}}sdt")
            content = ET.SubElement(control, f"{{{clean_subs.WORD_NAMESPACE}}}sdtContent")
            inserted = ET.SubElement(content, f"{{{clean_subs.WORD_NAMESPACE}}}ins")
            run = ET.SubElement(inserted, f"{{{clean_subs.WORD_NAMESPACE}}}r")
            text = ET.SubElement(run, f"{{{clean_subs.WORD_NAMESPACE}}}t")
            text.text = "Replacement translation."

            updated_xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            with ZipFile(input_path, "w", compression=ZIP_DEFLATED) as zout:
                for info, data in entries:
                    if info.filename == "word/document.xml":
                        data = updated_xml
                    zout.writestr(info, data)

            clean_subs.remove_sources_from_docx(input_path, output_path)

            cleaned_text = "\n".join(
                paragraph.text for paragraph in Document(output_path).paragraphs
            )
            self.assertIn("Replacement translation.", cleaned_text)

    def test_accepting_revisions_drops_leading_inserted_break_runs(self):
        root = ET.fromstring(
            b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            b"<w:body><w:p><w:pPr/><w:r><w:cr/></w:r><w:r><w:t>Summary text</w:t></w:r></w:p></w:body></w:document>"
        )

        clean_subs._strip_leading_break_runs(root)

        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraph = root.find(".//w:body/w:p", ns)
        self.assertEqual(len(paragraph.findall("w:r", ns)), 1)
        self.assertEqual("".join(t.text or "" for t in paragraph.findall(".//w:t", ns)), "Summary text")


if __name__ == "__main__":
    unittest.main()
