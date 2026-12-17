import re

from django.db.models import Sum

from resources.models import Diagram, StudyMaterial

TEXT_PREVIEW_BYTES = 64 * 1024


def total_storage_used(owner) -> int:
    """Materials + diagram images ka total (dono ek hi quota mein ginte hain)."""
    materials = StudyMaterial.objects.filter(owner=owner).aggregate(total=Sum("file_size"))["total"] or 0
    diagrams = Diagram.objects.filter(owner=owner).aggregate(total=Sum("file_size"))["total"] or 0
    return materials + diagrams


def clean_display_name(name: str) -> str:
    """User ke diye file name ko display ke liye saaf karo (path hatao, control characters hatao)."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return base[:255] or "file"


def read_text_preview(material) -> tuple[str, bool]:
    """TXT file ke shuru ka hissa (text, truncated?). Invalid bytes replace ho jate hain."""
    handle = material.file.open("rb")
    try:
        raw = handle.read(TEXT_PREVIEW_BYTES + 1)
    finally:
        handle.close()
    truncated = len(raw) > TEXT_PREVIEW_BYTES
    return raw[:TEXT_PREVIEW_BYTES].decode("utf-8", errors="replace"), truncated