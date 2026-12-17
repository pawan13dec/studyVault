from django.core.exceptions import ValidationError
from django.utils.text import slugify

MAX_MERMAID_CHARS = 20_000
MAX_DIAGRAM_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB


def clean_mermaid_code(raw: str) -> str:
    """Mermaid text ko normalize + validate karo (newlines ek jaise, khaali ya bahut bada nahi)."""
    code = (raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not code:
        raise ValidationError("Diagram code is required.")
    if "\x00" in code:
        raise ValidationError("Diagram code contains invalid characters.")
    if len(code) > MAX_MERMAID_CHARS:
        raise ValidationError(f"Diagram code is too long (maximum {MAX_MERMAID_CHARS:,} characters).")
    return code


def export_filename(diagram) -> str:
    """Download file ka safe naam: slugify sirf letters/digits/hyphen deta hai (header injection nahi)."""
    return f"{slugify(diagram.title) or 'diagram'}.mmd"