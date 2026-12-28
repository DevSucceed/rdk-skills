import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from rdk_input import extract_docx, read_records


class InputTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)

    def parse(self, ext, text):
        path = self.root / f"input.{ext}"
        path.write_text(text, encoding="utf-8-sig")
        return read_records(path)

    def word(self, body, rels="", media=None, numbering=None):
        path = self.root / "input.docx"
        with ZipFile(path, "w") as doc:
            doc.writestr("word/document.xml", f"""
                <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
                    xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
                    xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
                    <w:body>{body}</w:body>
                </w:document>""")
            if rels:
                doc.writestr("word/_rels/document.xml.rels", f"<Relationships>{rels}</Relationships>")
            if numbering:
                doc.writestr("word/numbering.xml", f"""
                    <w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                    {numbering}</w:numbering>""")
            for name, data in (media or {}).items():
                doc.writestr(name, data)
        return path

    def test_markdown(self):
        records = self.parse("md", """
            # Problems
            ## First
            - product: RDK X5
            * URL: https://docs.example.com/path#fragment
            screenshots: a.png | b.jpg
            ## Second
            产品：RDK S600
            页面标题：音频
            页面：https://docs.example.com/audio
            现象：示例：接口不一致
            截图：无
        """)
        self.assertEqual(records, [
            {"product": "RDK X5", "url": "https://docs.example.com/path#fragment",
             "screenshots": ["a.png", "b.jpg"]},
            {"product": "RDK S600", "page": "音频", "url": "https://docs.example.com/audio",
             "observed": "示例：接口不一致"},
        ])

    def test_csv(self):
        records = self.parse("csv", 'product,problem,severity,screenshots\nXBurn,"404, link",,a.png|b.jpg\n')
        self.assertEqual(records, [{"product": "XBurn", "problem": "404, link", "screenshots": ["a.png", "b.jpg"]}])

    def test_json(self):
        records = self.parse("json", '[{"product":"RDK X5","module":true,"screenshots":["a.png"]}]')
        self.assertEqual(records, [{"product": "RDK X5", "module": True, "screenshots": ["a.png"]}])

    def test_invalid_data(self):
        for ext, text in [
            ("json", "{}"), ("json", '[{"module": 1}]'), ("json", '[{"screenshots":[2]}]'),
            ("json", '[{"product":"a","产品":"b"}]'), ("json", '[{"product":"a","product":"b"}]'),
            ("md", "unstructured prose"),
            ("md", "url: a\nurl: b"), ("md", "## No fields"),
            ("csv", "product,typo\na,b"), ("csv", "product,severity\na,b,c"),
        ]:
            with self.subTest(ext=ext, text=text), self.assertRaises(ValueError):
                self.parse(ext, text)

    def test_word_paragraphs_and_hyperlink(self):
        path = self.word("""
            <w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>Report</w:t></w:r></w:p>
            <w:p><w:r><w:t>product: RDK </w:t></w:r><w:r><w:t>X5</w:t></w:r></w:p>
            <w:p><w:r><w:t>url: </w:t></w:r><w:hyperlink r:id="u"><w:r><w:t>Guide</w:t></w:r></w:hyperlink></w:p>
            <w:p><w:r><w:t>product: RDK S600</w:t></w:r></w:p>
        """, '<Relationship Id="u" TargetMode="External" Target="https://example.com/guide"/>')
        self.assertEqual(read_records(path), [
            {"product": "RDK X5", "url": "https://example.com/guide"}, {"product": "RDK S600"},
        ])
        text = extract_docx(path, self.root / "output").read_text(encoding="utf-8")
        self.assertIn("Guide (https://example.com/guide)", text)

    def test_review_explicit_list_labels_leave_structured_input_unchanged(self):
        path = self.word("""
            <w:p><w:pPr><w:numPr><w:numId w:val="3"/></w:numPr></w:pPr>
                <w:r><w:t>product: RDK S100</w:t></w:r></w:p>
            <w:p><w:pPr><w:numPr><w:numId w:val="4"/></w:numPr><w:ind w:left="453"/></w:pPr>
                <w:r><w:t>problem: Missing notice</w:t></w:r></w:p>
            <w:p><w:pPr><w:numPr><w:numId w:val="5"/></w:numPr><w:ind w:left="453"/></w:pPr>
                <w:r><w:t>page: Developer Kit</w:t></w:r></w:p>
            <w:p><w:pPr><w:numPr><w:numId w:val="5"/></w:numPr><w:ind w:left="453"/></w:pPr>
                <w:r><w:t>language: 英文</w:t></w:r></w:p>
        """, numbering="""
            <w:abstractNum w:abstractNumId="300"><w:lvl><w:start w:val="2"/>
                <w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
            <w:abstractNum w:abstractNumId="400"><w:lvl w:ilvl="0"><w:start w:val="1"/>
                <w:numFmt w:val="lowerLetter"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
            <w:num w:numId="3"><w:abstractNumId w:val="300"/></w:num>
            <w:num w:numId="4"><w:abstractNumId w:val="400"/></w:num>
            <w:num w:numId="5"><w:abstractNumId w:val="400"/>
                <w:lvlOverride w:ilvl="0"><w:startOverride w:val="2"/></w:lvlOverride></w:num>
        """)
        review = extract_docx(path, self.root / "output").read_text(encoding="utf-8")
        self.assertEqual(review.splitlines(), [
            "2. product: RDK S100", "  a. problem: Missing notice",
            "  b. page: Developer Kit", "  c. language: 英文"])
        self.assertEqual(read_records(path), [{"product": "RDK S100", "problem": "Missing notice",
                                               "page": "Developer Kit", "language": "英文"}])

    def test_review_unsupported_numbering_does_not_invent_labels(self):
        path = self.word("""
            <w:p><w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="7"/></w:numPr></w:pPr>
                <w:r><w:t>Nested item</w:t></w:r></w:p>
            <w:p><w:pPr><w:numPr><w:numId w:val="0"/></w:numPr></w:pPr>
                <w:r><w:t>Unnumbered</w:t></w:r></w:p>
        """, numbering="""
            <w:abstractNum w:abstractNumId="7"><w:lvl w:ilvl="1"><w:start w:val="1"/>
                <w:numFmt w:val="decimal"/><w:lvlText w:val="%1.%2."/></w:lvl></w:abstractNum>
            <w:num w:numId="7"><w:abstractNumId w:val="7"/></w:num>
        """)
        review = extract_docx(path, self.root / "output").read_text(encoding="utf-8")
        self.assertEqual(review.splitlines(), ["[list] Nested item", "Unnumbered"])

    def test_word_table(self):
        path = self.word("""
            <w:tbl>
                <w:tr><w:tc><w:p><w:r><w:t>产品</w:t></w:r></w:p></w:tc>
                      <w:tc><w:p><w:r><w:t>问题</w:t></w:r></w:p></w:tc></w:tr>
                <w:tr><w:tc><w:p><w:r><w:t>XBurn</w:t></w:r></w:p></w:tc>
                      <w:tc><w:p><w:r><w:t>下载失败</w:t></w:r></w:p></w:tc></w:tr>
            </w:tbl>""")
        self.assertEqual(read_records(path), [{"product": "XBurn", "problem": "下载失败"}])

    def test_word_review_images(self):
        path = self.word("""
            <w:p><w:r><w:t>Screenshot</w:t><w:drawing><a:blip r:embed="a"/></w:drawing></w:r></w:p>
            <w:p><w:r><w:drawing><a:blip r:embed="b"/><a:blip r:embed="a"/></w:drawing></w:r></w:p>
        """, """
            <Relationship Id="a" Target="media/IMG1.PNG"/>
            <Relationship Id="b" Target="/word/media/pic.jpeg"/>
        """, {"word/media/IMG1.PNG": b"png", "word/media/pic.jpeg": b"jpeg"})
        with self.assertRaisesRegex(ValueError, "extract_docx"):
            read_records(path)
        dest = self.root / "review"
        text = extract_docx(path, dest).read_text(encoding="utf-8")
        self.assertEqual(text.count("[screenshot-001.png]"), 2)
        self.assertEqual((dest / "screenshot-001.png").read_bytes(), b"png")
        self.assertEqual((dest / "screenshot-002.jpeg").read_bytes(), b"jpeg")
        with self.assertRaisesRegex(ValueError, "empty"):
            extract_docx(path, dest)
