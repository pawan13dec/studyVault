"""Upload ki hui file ko 3 tarah se check karna: extension, size, aur asli content."""
import zipfile
from dataclasses import dataclass
from pathlib import Path

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

_OOXML_CT = "application/vnd.openxmlformats-officedocument"
# extension -> (content-type jo hum serve karenge, content check ka naam)
ALLOWED_FILE_TYPES = {
    ".pdf": ("application/pdf", "pdf"),
    ".docx": (f"{_OOXML_CT}.wordprocessingml.document", "word"),
    ".pptx": (f"{_OOXML_CT}.presentationml.presentation", "powerpoint"),
    ".xlsx": (f"{_OOXML_CT}.spreadsheetml.sheet", "excel"),
    ".doc": ("application/msword", "ole"),
    ".ppt": ("application/vnd.ms-powerpoint", "ole"),
    ".xls": ("application/vnd.ms-excel", "ole"),
    ".txt": ("text/plain; charset=utf-8", "text"),
    ".png": ("image/png", "image"),
    ".jpg": ("image/jpeg", "image"),
    ".jpeg": ("image/jpeg", "image"),
    ".webp": ("image/webp", "image"),
    ".gif": ("image/gif", "image"),
}

_IMAGE_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP", ".gif": "GIF"}
_OOXML_PREFIX = {"word": "word/", "powerpoint": "ppt/", "excel": "xl/"}
_OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# .txt ke naam par chhupi hui executable/script/office files ko pakadne ke liye.
_BLOCKED_TEXT_PREFIXES = (b"MZ", b"\x7fELF", b"#!", b"%PDF", b"PK\x03\x04", _OLE_SIGNATURE)

MAX_ZIP_ENTRIES = 20_000
MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024  # zip-bomb se bachav (hum kabhi extract nahi karte)


@dataclass(frozen=True)
class ValidatedFile:
    extension: str
    content_type: str


def _mismatch() -> ValidationError:
    return ValidationError("The file's content does not match its extension, so it was rejected.")


def _head(upload, size: int = 8192) -> bytes:
    upload.seek(0)
    return upload.read(size)


def _check_pdf(upload, extension):
    if b"%PDF-" not in _head(upload, 1024):
        raise _mismatch()


def _check_ole(upload, extension):
    if not _head(upload, 8).startswith(_OLE_SIGNATURE):
        raise _mismatch()


def _check_text(upload, extension):
    head = _head(upload)
    if b"\x00" in head or head.startswith(_BLOCKED_TEXT_PREFIXES):
        raise ValidationError("This does not look like a plain-text file.")


def _check_image(upload, extension):
    upload.seek(0)
    try:
        with Image.open(upload) as image:
            image_format = image.format
            image.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError("This is not a valid image file.")
    if image_format != _IMAGE_FORMATS[extension]:
        raise _mismatch()


def _check_ooxml(upload, kind):
    upload.seek(0)
    try:
        with zipfile.ZipFile(upload) as archive:
            infos = archive.infolist()
    except zipfile.BadZipFile:
        raise _mismatch()
    if len(infos) > MAX_ZIP_ENTRIES or sum(info.file_size for info in infos) > MAX_UNCOMPRESSED_BYTES:
        raise ValidationError("This document is too large or complex to accept.")
    names = [info.filename for info in infos]
    if "[Content_Types].xml" not in names:
        raise _mismatch()
    if not any(name.startswith(_OOXML_PREFIX[kind]) for name in names):
        raise _mismatch()
    if any(name.lower().endswith("vbaproject.bin") for name in names):
        raise ValidationError("Documents that contain macros are not allowed.")


def _run_check(upload, check_name, extension):
    if check_name == "pdf":
        _check_pdf(upload, extension)
    elif check_name == "ole":
        _check_ole(upload, extension)
    elif check_name == "text":
        _check_text(upload, extension)
    elif check_name == "image":
        _check_image(upload, extension)
    else:
        _check_ooxml(upload, check_name)


def validate_uploaded_file(upload, *, max_bytes: int, allowed_extensions=None) -> ValidatedFile:
    """allowed_extensions=None ka matlab saari known types; warna sirf woh jo di gayi hain."""
    extension = Path(upload.name).suffix.lower()
    known = set(ALLOWED_FILE_TYPES)
    permitted = known if allowed_extensions is None else known & set(allowed_extensions)
    if extension not in permitted:
        raise ValidationError(f"This file type is not allowed. Allowed types: {', '.join(sorted(permitted))}")
    if upload.size == 0:
        raise ValidationError("The file is empty.")
    if upload.size > max_bytes:
        raise ValidationError(f"The file is too large. Maximum size is {max_bytes // (1024 * 1024)} MB.")

    content_type, check_name = ALLOWED_FILE_TYPES[extension]
    try:
        _run_check(upload, check_name, extension)
    finally:
        upload.seek(0)  # check ke baad file pointer shuru par, warna save khaali file karega
    return ValidatedFile(extension=extension, content_type=content_type)