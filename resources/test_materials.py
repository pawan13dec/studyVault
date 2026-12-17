import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from learning.models import Course, Subject, Topic
from resources.models import StudyMaterial, Tag

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"
PDF_BODY = b"%PDF-1.4\nhello\n%%EOF\n"
YOUTUBE_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def pdf_file(name="Notes.pdf", body=PDF_BODY):
    return SimpleUploadedFile(name, body, content_type="application/pdf")


def upload_data(file, **overrides):
    data = {"file": file, "title": "", "description": "", "author": "", "source_url": "", "tags_text": ""}
    data.update(overrides)
    return data


def link_data(**overrides):
    data = {
        "kind": "website", "title": "Django docs", "source_url": "https://docs.djangoproject.com/",
        "author": "", "description": "", "tags_text": "",
    }
    data.update(overrides)
    return data


def make_link(owner, title="A link", **extra):
    return StudyMaterial.objects.create(
        owner=owner, kind="website", title=title, source_url="https://example.com/", **extra
    )


def make_file_material(owner, title="A file", name="a.pdf", body=PDF_BODY, ext=".pdf", ctype="application/pdf"):
    return StudyMaterial.objects.create(
        owner=owner, kind="file", title=title, file=ContentFile(body, name=name),
        original_name=name, file_ext=ext, file_size=len(body), content_type=ctype,
    )


class MaterialTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Tests ki files real private_media/ mein nahi, temporary folder mein jati hain.
        cls._tmp = tempfile.mkdtemp(prefix="studyvault_private_")
        cls._field = StudyMaterial._meta.get_field("file")
        cls._original_storage = cls._field.storage
        cls._field.storage = FileSystemStorage(location=cls._tmp)

    @classmethod
    def tearDownClass(cls):
        cls._field.storage = cls._original_storage
        shutil.rmtree(cls._tmp, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.subject = Subject.objects.create(owner=self.alice, name="Python")
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_file = make_file_material(self.bob, title="Bob private", name="bob.pdf")
        self.bob_link = make_link(self.bob, title="Bob link")
        self.client.force_login(self.alice)


class UploadTests(MaterialTestCase):
    url = reverse("resources:material_upload")

    def test_upload_pdf_defaults_title_and_stores_safely(self):
        response = self.client.post(self.url, upload_data(pdf_file("Linear Algebra.pdf")))
        material = StudyMaterial.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("resources:material_detail", args=[material.pk]))
        self.assertEqual(material.title, "Linear Algebra")
        self.assertEqual(material.original_name, "Linear Algebra.pdf")
        self.assertEqual((material.kind, material.file_ext, material.content_type), ("file", ".pdf", "application/pdf"))
        self.assertTrue(material.file.name.startswith(f"materials/user_{self.alice.pk}/"))
        self.assertNotIn("Linear", material.file.name)  # original naam disk par nahi jata

    def test_upload_with_tags_and_links(self):
        course = Course.objects.create(owner=self.alice, subject=self.subject, title="Django")
        topic = Topic.objects.create(owner=self.alice, course=course, title="Models")
        self.client.post(self.url, upload_data(pdf_file(), tags_text="Django, ORM", topic=topic.pk))
        material = StudyMaterial.objects.get(owner=self.alice)
        self.assertEqual(sorted(material.tags.values_list("name", flat=True)), ["django", "orm"])
        self.assertEqual((material.course, material.subject), (course, self.subject))

    def test_fake_and_dangerous_files_are_rejected(self):
        cases = [
            pdf_file("fake.pdf", b"this is plain text"),
            pdf_file("virus.pdf", b"MZ\x90\x00" + b"\x00" * 40),
            SimpleUploadedFile("tool.exe", b"MZ\x90\x00"),
            SimpleUploadedFile("page.html", b"<script>alert(1)</script>"),
        ]
        for file in cases:
            response = self.client.post(self.url, upload_data(file))
            self.assertEqual(response.status_code, 200, file.name)
        self.assertFalse(StudyMaterial.objects.filter(owner=self.alice).exists())

    def test_cannot_link_another_users_subject(self):
        response = self.client.post(self.url, upload_data(pdf_file(), subject=self.bob_subject.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(StudyMaterial.objects.filter(owner=self.alice).exists())

    @override_settings(MATERIAL_USER_QUOTA_BYTES=60)
    def test_storage_quota_is_enforced(self):
        body = b"%PDF-1.4\n" + b"x" * 31  # 40 bytes
        self.client.post(self.url, upload_data(pdf_file("one.pdf", body)))
        response = self.client.post(self.url, upload_data(pdf_file("two.pdf", body)))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(StudyMaterial.objects.filter(owner=self.alice).count(), 1)


class LinkTests(MaterialTestCase):
    url = reverse("resources:material_add_link")

    def test_add_website_link(self):
        self.client.post(self.url, link_data())
        material = StudyMaterial.objects.get(owner=self.alice)
        self.assertEqual((material.kind, material.youtube_id), ("website", ""))

    def test_unsafe_schemes_are_rejected(self):
        for bad in ("javascript:alert(1)", "ftp://example.com/file", "data:text/html,hi"):
            response = self.client.post(self.url, link_data(source_url=bad))
            self.assertEqual(response.status_code, 200, bad)
        self.assertFalse(StudyMaterial.objects.filter(owner=self.alice).exists())

    def test_youtube_url_is_detected_automatically(self):
        self.client.post(self.url, link_data(kind="article", source_url=YOUTUBE_URL, title="Video"))
        material = StudyMaterial.objects.get(owner=self.alice)
        self.assertEqual((material.kind, material.youtube_id), ("youtube", "dQw4w9WgXcQ"))
        response = self.client.get(reverse("resources:material_detail", args=[material.pk]))
        self.assertContains(response, "youtube-nocookie.com/embed/dQw4w9WgXcQ")

    def test_youtube_kind_requires_a_youtube_url(self):
        response = self.client.post(self.url, link_data(kind="youtube", source_url="https://example.com/v"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(StudyMaterial.objects.filter(owner=self.alice).exists())

    def test_edit_link(self):
        material = make_link(self.alice, title="Old")
        url = reverse("resources:material_update", args=[material.pk])
        response = self.client.post(url, {"title": "New", "source_url": "https://example.org/x", "tags_text": "web"})
        self.assertRedirects(response, reverse("resources:material_detail", args=[material.pk]))
        material.refresh_from_db()
        self.assertEqual((material.title, material.source_url), ("New", "https://example.org/x"))

    def test_edit_link_requires_url(self):
        material = make_link(self.alice)
        url = reverse("resources:material_update", args=[material.pk])
        response = self.client.post(url, {"title": "No url", "source_url": "", "tags_text": ""})
        self.assertEqual(response.status_code, 200)


class AccessTests(MaterialTestCase):
    def read(self, response):
        content = b"".join(response.streaming_content)
        response.close()
        return content

    def test_owner_can_download_as_attachment(self):
        material = make_file_material(self.alice, name="Notes.pdf")
        response = self.client.get(reverse("resources:material_download", args=[material.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("Notes.pdf", response["Content-Disposition"])
        self.assertEqual(self.read(response), PDF_BODY)

    def test_pdf_preview_is_inline_and_frameable(self):
        material = make_file_material(self.alice)
        response = self.client.get(reverse("resources:material_preview", args=[material.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")
        self.read(response)

    def test_office_files_have_no_preview(self):
        material = make_file_material(self.alice, name="a.docx", ext=".docx", ctype="application/x-test")
        response = self.client.get(reverse("resources:material_preview", args=[material.pk]))
        self.assertEqual(response.status_code, 404)

    def test_other_users_material_is_never_accessible(self):
        for name in ("material_detail", "material_update", "material_delete", "material_download", "material_preview"):
            url = reverse(f"resources:{name}", args=[self.bob_file.pk])
            self.assertEqual(self.client.get(url).status_code, 404, name)
        toggle = reverse("resources:material_toggle", args=[self.bob_link.pk, "bookmark"])
        self.assertEqual(self.client.post(toggle).status_code, 404)
        delete = reverse("resources:material_delete", args=[self.bob_link.pk])
        self.assertEqual(self.client.post(delete).status_code, 404)
        self.assertTrue(StudyMaterial.objects.filter(pk=self.bob_link.pk).exists())

    def test_anonymous_user_cannot_download(self):
        material = make_file_material(self.alice)
        self.client.logout()
        url = reverse("resources:material_download", args=[material.pk])
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    def test_text_preview_is_escaped(self):
        material = make_file_material(
            self.alice, name="x.txt", body=b"<script>alert(1)</script> hello", ext=".txt", ctype="text/plain"
        )
        response = self.client.get(reverse("resources:material_detail", args=[material.pk]))
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt; hello")
        self.assertNotContains(response, "<script>alert(1)</script>")


class ListAndActionTests(MaterialTestCase):
    url = reverse("resources:material_list")

    def titles(self, response):
        return [m.title for m in response.context["materials"]]

    def test_list_shows_only_own_materials(self):
        make_link(self.alice, title="Mine")
        self.assertEqual(self.titles(self.client.get(self.url)), ["Mine"])

    def test_search_and_kind_filter(self):
        make_link(self.alice, title="Django guide", author="Jane Doe")
        make_file_material(self.alice, title="Algebra")
        self.assertEqual(self.titles(self.client.get(self.url, {"q": "jane"})), ["Django guide"])
        self.assertEqual(self.titles(self.client.get(self.url, {"kind": "file"})), ["Algebra"])

    def test_tag_filter_ignores_other_users_tags(self):
        mine = make_link(self.alice, title="Tagged")
        make_link(self.alice, title="Plain")
        tag = Tag.objects.create(owner=self.alice, name="django")
        mine.tags.add(tag)
        self.assertEqual(self.titles(self.client.get(self.url, {"tag": tag.pk})), ["Tagged"])
        bob_tag = Tag.objects.create(owner=self.bob, name="secret")
        self.bob_link.tags.add(bob_tag)
        self.assertEqual(self.titles(self.client.get(self.url, {"tag": bob_tag.pk})), [])

    def test_bookmark_and_archive_toggles(self):
        material = make_link(self.alice)
        for action, field in (("bookmark", "is_bookmarked"), ("archive", "is_archived")):
            self.client.post(reverse("resources:material_toggle", args=[material.pk, action]))
            material.refresh_from_db()
            self.assertTrue(getattr(material, field), field)
        self.assertEqual(self.titles(self.client.get(self.url)), [])
        self.assertEqual(len(self.client.get(self.url, {"view": "archived"}).context["materials"]), 1)

    def test_unknown_toggle_action_returns_404(self):
        material = make_link(self.alice)
        self.assertEqual(
            self.client.post(reverse("resources:material_toggle", args=[material.pk, "owner"])).status_code, 404
        )

    def test_deleting_material_removes_the_stored_file(self):
        material = make_file_material(self.alice)
        storage = material.file.storage
        name = material.file.name
        self.assertTrue(storage.exists(name))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("resources:material_delete", args=[material.pk]))
        self.assertFalse(StudyMaterial.objects.filter(pk=material.pk).exists())
        self.assertFalse(storage.exists(name))

    def test_dashboard_counts_only_own_active_materials(self):
        make_link(self.alice)
        make_link(self.alice, title="Archived", is_archived=True)
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.context["stats"]["materials"], 1)