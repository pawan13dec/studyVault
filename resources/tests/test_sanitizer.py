from django.test import SimpleTestCase

from resources.services.notes import parse_tag_names
from resources.services.sanitizer import html_to_text, sanitize_html


class SanitizerTests(SimpleTestCase):
    def test_script_tag_and_its_content_are_removed(self):
        cleaned = sanitize_html("<p>Hi</p><script>alert(1)</script>")
        self.assertIn("<p>Hi</p>", cleaned)
        self.assertNotIn("script", cleaned)
        self.assertNotIn("alert", cleaned)

    def test_event_handler_attributes_are_removed(self):
        cleaned = sanitize_html('<img src="/x.png" onerror="alert(1)">')
        self.assertNotIn("onerror", cleaned)

    def test_javascript_links_are_removed(self):
        cleaned = sanitize_html('<a href="javascript:alert(1)">click</a>')
        self.assertNotIn("javascript:", cleaned)

    def test_external_links_get_noopener(self):
        cleaned = sanitize_html('<a href="https://example.com">x</a>')
        self.assertIn("noopener", cleaned)

    def test_only_whitelisted_classes_survive(self):
        cleaned = sanitize_html('<mark class="marker-yellow evil-class">hi</mark>')
        self.assertIn("marker-yellow", cleaned)
        self.assertNotIn("evil-class", cleaned)

    def test_code_blocks_and_tables_are_preserved(self):
        code = '<pre><code class="language-python">print(1)</code></pre>'
        table = '<figure class="table"><table><tbody><tr><td>1</td></tr></tbody></table></figure>'
        self.assertEqual(sanitize_html(code), code)
        self.assertIn("<table>", sanitize_html(table))

    def test_relative_image_urls_are_kept(self):
        cleaned = sanitize_html('<img src="/notes/images/abc/" alt="diagram">')
        self.assertIn('src="/notes/images/abc/"', cleaned)

    def test_style_attribute_is_removed(self):
        cleaned = sanitize_html('<p style="position:fixed">x</p>')
        self.assertNotIn("style", cleaned)

    def test_html_to_text_separates_blocks_and_unescapes(self):
        self.assertEqual(html_to_text("<p>Hello</p><p>World &amp; co</p>"), "Hello World & co")
        self.assertEqual(html_to_text("a<br>b"), "a b")


class TagParsingTests(SimpleTestCase):
    def test_parse_lowercases_strips_and_dedupes(self):
        self.assertEqual(parse_tag_names("Django, ORM , django,, "), ["django", "orm"])

    def test_parse_empty(self):
        self.assertEqual(parse_tag_names(""), [])