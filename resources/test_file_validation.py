import io
import zipfile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image

from resources.services.file_validation import validate_uploaded_file
from resources.services.web_links import extract_youtube_id

MAX = 1024 * 1024


def upload(name, data):
    return SimpleUploadedFile(name, data)


def make_zip(names):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "x")
    return buffer.getvalue()


def make_png():
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), "red").save(buffer, format="PNG")
    return buffer.getvalue()


class FileValidationTests(SimpleTestCase):
    def test_valid_pdf_and_content_type(self):
        result = validate_uploaded_file(upload("a.pdf", b"%PDF-1.4\nbody"), max_bytes=MAX)
        self.assertEqual((result.extension, result.content_type), (".pdf", "application/pdf"))

    def test_text_renamed_to_pdf_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.pdf", b"just some text"), max_bytes=MAX)

    def test_executable_renamed_to_pdf_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.pdf", b"MZ\x90\x00" + b"\x00" * 50), max_bytes=MAX)

    def test_disallowed_extensions_are_rejected(self):
        for name in ("a.exe", "a.php", "a.html", "a.svg", "a.js", "a.docm", "noextension"):
            with self.assertRaises(ValidationError, msg=name):
                validate_uploaded_file(upload(name, b"%PDF-1.4"), max_bytes=MAX)

    def test_empty_and_oversized_files_are_rejected(self):
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.txt", b""), max_bytes=MAX)
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.txt", b"x" * 20), max_bytes=10)

    def test_valid_docx_pptx_xlsx(self):
        cases = {
            "a.docx": ["[Content_Types].xml", "word/document.xml"],
            "a.pptx": ["[Content_Types].xml", "ppt/presentation.xml"],
            "a.xlsx": ["[Content_Types].xml", "xl/workbook.xml"],
        }
        for name, entries in cases.items():
            validate_uploaded_file(upload(name, make_zip(entries)), max_bytes=MAX)

    def test_zip_with_wrong_structure_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.docx", make_zip(["notes.txt"])), max_bytes=MAX)
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.docx", b"not a zip"), max_bytes=MAX)

    def test_docx_with_macros_is_rejected(self):
        data = make_zip(["[Content_Types].xml", "word/document.xml", "word/vbaProject.bin"])
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.docx", data), max_bytes=MAX)

    def test_legacy_office_needs_ole_signature(self):
        ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 20
        validate_uploaded_file(upload("a.xls", ole), max_bytes=MAX)
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.xls", b"hello"), max_bytes=MAX)

    def test_valid_and_fake_images(self):
        validate_uploaded_file(upload("a.png", make_png()), max_bytes=MAX)
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.png", b"not really a png"), max_bytes=MAX)
        with self.assertRaises(ValidationError):  # PNG content, .jpg extension
            validate_uploaded_file(upload("a.jpg", make_png()), max_bytes=MAX)

    def test_text_file_rules(self):
        validate_uploaded_file(upload("a.txt", "hello \u0939\u093f\u0902\u0926\u0940".encode()), max_bytes=MAX)
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.txt", b"abc\x00def"), max_bytes=MAX)
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload("a.txt", b"MZ" + b"abc" * 10), max_bytes=MAX)

    def test_file_pointer_is_reset_after_validation(self):
        file = upload("a.pdf", b"%PDF-1.4\nbody")
        validate_uploaded_file(file, max_bytes=MAX)
        self.assertEqual(file.read(5), b"%PDF-")


class YouTubeIdTests(SimpleTestCase):
    def test_valid_urls(self):
        vid = "dQw4w9WgXcQ"
        for url in (
            f"https://www.youtube.com/watch?v={vid}&t=3s",
            f"https://youtu.be/{vid}?si=abc",
            f"https://www.youtube.com/embed/{vid}",
            f"https://www.youtube.com/shorts/{vid}",
            f"https://m.youtube.com/watch?v={vid}",
        ):
            self.assertEqual(extract_youtube_id(url), vid, url)

    def test_invalid_urls(self):
        for url in (
            "https://evil.com/watch?v=dQw4w9WgXcQ",
            "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=short",
            "https://www.youtube.com/@somechannel",
            "javascript:alert(1)",
            "",
        ):
            self.assertIsNone(extract_youtube_id(url), url)