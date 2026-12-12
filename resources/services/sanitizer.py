"""Rich-text HTML ko safe banana (XSS se bachav).

Rule: sirf woh tags/attributes allowed hain jo CKEditor ke hamare features banate hain.
Baaki sab (script, onclick, javascript: links, style, iframe ...) hata diya jata hai.
"""
import html
import re

import nh3
from django.utils.html import strip_tags

CODE_LANGUAGES = ("plaintext", "python", "sql", "javascript", "html", "css", "java", "bash", "json")
HIGHLIGHT_CLASSES = {"marker-yellow", "marker-green", "marker-pink", "marker-blue", "pen-red", "pen-green"}

ALLOWED_TAGS = {
    "p", "br", "hr", "h2", "h3", "h4",
    "strong", "em", "u", "s", "code", "pre", "mark", "blockquote",
    "ul", "ol", "li", "a", "img",
    "figure", "figcaption",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td",
}

# "class" yahan nahi likhte: classes ALLOWED_CLASSES se control hoti hain.
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "alt", "width", "height"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
    "ol": {"start"},
}

ALLOWED_CLASSES = {
    "figure": {"image", "table"},
    "mark": HIGHLIGHT_CLASSES,
    "code": {f"language-{language}" for language in CODE_LANGUAGES},
}

ALLOWED_URL_SCHEMES = {"http", "https", "mailto"}


def sanitize_html(raw_html: str) -> str:
    return nh3.clean(
        raw_html or "",
        tags=ALLOWED_TAGS,
        clean_content_tags={"script", "style"},  # in tags ka andar ka content bhi hata do
        attributes=ALLOWED_ATTRIBUTES,
        allowed_classes=ALLOWED_CLASSES,
        url_schemes=ALLOWED_URL_SCHEMES,
        link_rel="noopener noreferrer",
        strip_comments=True,
    )


_BLOCK_TAG = re.compile(
    r"</?(?:p|li|ul|ol|h[1-6]|tr|td|th|table|blockquote|pre|figure|figcaption)\b[^>]*>|<br\s*/?>",
    re.IGNORECASE,
)


def html_to_text(clean_html: str) -> str:
    """Search/excerpt ke liye plain text. Block tags ki jagah space (warna 'HelloWorld' ban jata)."""
    spaced = _BLOCK_TAG.sub(" ", clean_html or "")
    text = html.unescape(strip_tags(spaced))
    return " ".join(text.split())