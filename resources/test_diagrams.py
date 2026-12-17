import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from learning.models import Course, Subject, Topic
from resources.models import Diagram, Note, StudyMaterial, Tag
from resources.services.diagrams import MAX_MERMAID_CHARS
from resources.services.materials import total_storage_used

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"
MERMAID = "flowchart TD\n    A[Start] --> B[End]"


def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), "red").save(buffer, format="PNG")
    return buffer.getvalue()


def png_file(name="diagram.png"):
    return SimpleUploadedFile(name, png_bytes(), content_type="image/png")


def mermaid_data(**overrides):
    data = {"title": "Login flow", "kind": "flowchart", "mermaid_code": MERMAID, "description": "", "tags_text": ""}
    data.update(overrides)
    return data


def image_data(file, **overrides):
    data = {"file": file, "title": "", "kind": "other", "description": "", "tags_text": ""}
    data.update(overrides)
    return data


def make_mermaid(owner, title="Flow", **extra):
    return Diagram.objects.create(owner=owner, title=title, source="mermaid", mermaid_code=MERMAID, **extra)


def make_image_diagram(owner, title="Pic", **extra):
    body = png_bytes()
    return Diagram.objects.create(
        owner=owner, title=title, source="image", kind="other",
        file=ContentFile(body, name="a.png"), original_name="a.png", file_ext=".png",
        file_size=len(body), content_type="image/png", **extra,
    )


class DiagramTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Tests ki files real private_media/ mein nahi, temporary folder mein jati hain.
        cls._tmp = tempfile.mkdtemp(prefix="studyvault_diagrams_")
        cls._fields = [StudyMaterial._meta.get_field("file"), Diagram._meta.get_field("file")]
        cls._originals = [field.storage for field in cls._fields]
        for field in cls._fields:
            field.storage = FileSystemStorage(location=cls._tmp)

    @classmethod
    def tearDownClass(cls):
        for field, original in zip(cls._fields, cls._originals):
            field.storage = original
        shutil.rmtree(cls._tmp, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.subject = Subject.objects.create(owner=self.alice, name="Python")
        self.course = Course.objects.create(owner=self.alice, subject=self.subject, title="Django")
        self.topic = Topic.objects.create(owner=self.alice, course=self.course, title="Models")
        self.alice_note = Note.objects.create(owner=self.alice, title="Alice note")
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_note = Note.objects.create(owner=self.bob, title="Bob note")
        self.bob_mermaid = make_mermaid(self.bob, title="Bob flow")
        self.bob_image = make_image_diagram(self.bob, title="Bob pic")
        self.client.force_login(self.alice)


class MermaidCreateTests(DiagramTestCase):
    url = reverse("resources:diagram_create")

    def test_create_mermaid_diagram(self):
        response = self.client.post(self.url, mermaid_data(tags_text="Flow, UML"))
        diagram = Diagram.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("resources:diagram_detail", args=[diagram.pk]))
        self.assertEqual((diagram.source, diagram.kind, diagram.mermaid_code), ("mermaid", "flowchart", MERMAID))
        self.assertEqual(sorted(diagram.tags.values_list("name", flat=True)), ["flow", "uml"])

    def test_code_is_normalized(self):
        self.client.post(self.url, mermaid_data(mermaid_code="flowchart TD\r\n  A --> B\r\n\r\n"))
        self.assertEqual(Diagram.objects.get(owner=self.alice).mermaid_code, "flowchart TD\n  A --> B")

    def test_empty_and_oversized_code_are_rejected(self):
        for code in ("   ", "A" * (MAX_MERMAID_CHARS + 1)):
            response = self.client.post(self.url, mermaid_data(mermaid_code=code))
            self.assertEqual(response.status_code, 200)
        self.assertFalse(Diagram.objects.filter(owner=self.alice).exists())

    def test_choosing_a_topic_fills_course_and_subject(self):
        self.client.post(self.url, mermaid_data(topic=self.topic.pk))
        diagram = Diagram.objects.get(owner=self.alice)
        self.assertEqual((diagram.course, diagram.subject), (self.course, self.subject))

    def test_can_link_own_note(self):
        self.client.post(self.url, mermaid_data(notes=[self.alice_note.pk]))
        diagram = Diagram.objects.get(owner=self.alice)
        self.assertEqual(list(diagram.notes.all()), [self.alice_note])

    def test_cannot_link_another_users_note_or_subject(self):
        for extra in ({"notes": [self.bob_note.pk]}, {"subject": self.bob_subject.pk}):
            response = self.client.post(self.url, mermaid_data(**extra))
            self.assertEqual(response.status_code, 200, extra)
        self.assertFalse(Diagram.objects.filter(owner=self.alice).exists())

    def test_form_is_prefilled_from_query_string(self):
        response = self.client.get(self.url, {"note": self.alice_note.pk, "kind": "mind_map"})
        initial = response.context["form"].initial
        self.assertEqual(initial["notes"], [self.alice_note.pk])
        self.assertEqual(initial["kind"], "mind_map")

    def test_other_users_note_in_query_string_is_ignored(self):
        response = self.client.get(self.url, {"note": self.bob_note.pk})
        self.assertNotIn("notes", response.context["form"].initial)


class ImageUploadTests(DiagramTestCase):
    url = reverse("resources:diagram_upload")

    def test_upload_image_defaults_title_and_stores_privately(self):
        response = self.client.post(self.url, image_data(png_file("System Design.png")))
        diagram = Diagram.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("resources:diagram_detail", args=[diagram.pk]))
        self.assertEqual(diagram.title, "System Design")
        self.assertEqual((diagram.source, diagram.file_ext, diagram.content_type), ("image", ".png", "image/png"))
        self.assertTrue(diagram.file.name.startswith(f"diagrams/user_{self.alice.pk}/"))
        self.assertNotIn("System", diagram.file.name)

    def test_non_image_and_dangerous_uploads_are_rejected(self):
        pdf = SimpleUploadedFile("doc.pdf", b"%PDF-1.4\nbody")
        cases = [
            SimpleUploadedFile("fake.png", b"this is not a png"),
            pdf,  # PDF valid hai, par diagram ke liye sirf images allowed
            SimpleUploadedFile("pic.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"),
            SimpleUploadedFile("shell.php", png_bytes()),
        ]
        for file in cases:
            response = self.client.post(self.url, image_data(file))
            self.assertEqual(response.status_code, 200, file.name)
        self.assertFalse(Diagram.objects.filter(owner=self.alice).exists())

    def test_storage_quota_is_enforced(self):
        size = len(png_bytes())
        with override_settings(MATERIAL_USER_QUOTA_BYTES=size + 10):
            self.client.post(self.url, image_data(png_file("one.png")))
            response = self.client.post(self.url, image_data(png_file("two.png")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Diagram.objects.filter(owner=self.alice).count(), 1)

    def test_quota_counts_materials_and_diagrams_together(self):
        diagram = make_image_diagram(self.alice)
        StudyMaterial.objects.create(
            owner=self.alice, kind="website", title="x", source_url="https://example.com/", file_size=50
        )
        self.assertEqual(total_storage_used(self.alice), diagram.file_size + 50)


class AccessTests(DiagramTestCase):
    def test_owner_sees_image_inline(self):
        diagram = make_image_diagram(self.alice)
        response = self.client.get(reverse("resources:diagram_image", args=[diagram.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertNotIn("attachment", response.get("Content-Disposition", ""))
        response.close()

    def test_owner_can_download_image_as_attachment(self):
        diagram = make_image_diagram(self.alice)
        response = self.client.get(reverse("resources:diagram_download", args=[diagram.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("a.png", response["Content-Disposition"])
        response.close()

    def test_mermaid_export_is_a_safe_mmd_attachment(self):
        diagram = make_mermaid(self.alice, title="Login flow")
        response = self.client.get(reverse("resources:diagram_download", args=[diagram.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="login-flow.mmd"')
        self.assertTrue(response["Content-Type"].startswith("text/plain"))
        self.assertEqual(response.content.decode(), MERMAID)

    def test_image_endpoint_returns_404_for_mermaid_diagram(self):
        diagram = make_mermaid(self.alice)
        self.assertEqual(self.client.get(reverse("resources:diagram_image", args=[diagram.pk])).status_code, 404)

    def test_other_users_diagrams_are_never_accessible(self):
        for diagram in (self.bob_mermaid, self.bob_image):
            for name in ("diagram_detail", "diagram_update", "diagram_delete", "diagram_download", "diagram_image"):
                url = reverse(f"resources:{name}", args=[diagram.pk])
                self.assertEqual(self.client.get(url).status_code, 404, f"{name} {diagram.source}")
        toggle = reverse("resources:diagram_toggle", args=[self.bob_mermaid.pk, "bookmark"])
        self.assertEqual(self.client.post(toggle).status_code, 404)
        delete = reverse("resources:diagram_delete", args=[self.bob_mermaid.pk])
        self.assertEqual(self.client.post(delete).status_code, 404)
        self.assertTrue(Diagram.objects.filter(pk=self.bob_mermaid.pk).exists())

    def test_anonymous_user_cannot_view_image(self):
        diagram = make_image_diagram(self.alice)
        self.client.logout()
        url = reverse("resources:diagram_image", args=[diagram.pk])
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    def test_malicious_code_cannot_break_out_of_the_page(self):
        evil = 'flowchart TD\n  A["</script><script>alert(1)</script>"] --> B'
        diagram = make_mermaid(self.alice, mermaid_code=evil) if False else Diagram.objects.create(
            owner=self.alice, title="Evil", source="mermaid", mermaid_code=evil
        )
        response = self.client.get(reverse("resources:diagram_detail", args=[diagram.pk]))
        self.assertContains(response, 'id="mermaidCode"')
        self.assertNotContains(response, "<script>alert(1)</script>")


class ListAndActionTests(DiagramTestCase):
    url = reverse("resources:diagram_list")

    def titles(self, response):
        return [d.title for d in response.context["diagrams"]]

    def test_list_shows_only_own_diagrams(self):
        make_mermaid(self.alice, title="Mine")
        self.assertEqual(self.titles(self.client.get(self.url)), ["Mine"])

    def test_search_kind_and_source_filters(self):
        make_mermaid(self.alice, title="Auth flow", kind="flowchart")
        make_image_diagram(self.alice, title="Brain map")
        Diagram.objects.filter(title="Brain map").update(kind="mind_map")
        self.assertEqual(self.titles(self.client.get(self.url, {"q": "auth"})), ["Auth flow"])
        self.assertEqual(self.titles(self.client.get(self.url, {"q": "A[Start]"})), ["Auth flow"])  # code mein search
        self.assertEqual(self.titles(self.client.get(self.url, {"kind": "mind_map"})), ["Brain map"])
        self.assertEqual(self.titles(self.client.get(self.url, {"source": "image"})), ["Brain map"])

    def test_tag_filter_ignores_other_users_tags(self):
        mine = make_mermaid(self.alice, title="Tagged")
        make_mermaid(self.alice, title="Plain")
        tag = Tag.objects.create(owner=self.alice, name="uml")
        mine.tags.add(tag)
        self.assertEqual(self.titles(self.client.get(self.url, {"tag": tag.pk})), ["Tagged"])
        bob_tag = Tag.objects.create(owner=self.bob, name="secret")
        self.bob_mermaid.tags.add(bob_tag)
        self.assertEqual(self.titles(self.client.get(self.url, {"tag": bob_tag.pk})), [])

    def test_bookmark_and_archive_toggles(self):
        diagram = make_mermaid(self.alice)
        for action, field in (("bookmark", "is_bookmarked"), ("archive", "is_archived")):
            self.client.post(reverse("resources:diagram_toggle", args=[diagram.pk, action]))
            diagram.refresh_from_db()
            self.assertTrue(getattr(diagram, field), field)
        self.assertEqual(self.titles(self.client.get(self.url)), [])
        self.assertEqual(len(self.client.get(self.url, {"view": "archived"}).context["diagrams"]), 1)

    def test_unknown_toggle_action_returns_404(self):
        diagram = make_mermaid(self.alice)
        self.assertEqual(
            self.client.post(reverse("resources:diagram_toggle", args=[diagram.pk, "owner"])).status_code, 404
        )

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{reverse('accounts:login')}?next={self.url}")


class EditDeleteTests(DiagramTestCase):
    def test_edit_mermaid_diagram(self):
        diagram = make_mermaid(self.alice, title="Old")
        url = reverse("resources:diagram_update", args=[diagram.pk])
        response = self.client.post(
            url,
            {
                "title": "New", "kind": "mind_map", "mermaid_code": "mindmap\n  root((X))",
                "description": "", "tags_text": "map", "notes": [self.alice_note.pk],
            },
        )
        self.assertRedirects(response, reverse("resources:diagram_detail", args=[diagram.pk]))
        diagram.refresh_from_db()
        self.assertEqual((diagram.title, diagram.kind, diagram.mermaid_code), ("New", "mind_map", "mindmap\n  root((X))"))
        self.assertEqual(list(diagram.notes.all()), [self.alice_note])

    def test_edit_image_diagram_has_no_code_field(self):
        diagram = make_image_diagram(self.alice, title="Old")
        url = reverse("resources:diagram_update", args=[diagram.pk])
        form = self.client.get(url).context["form"]
        self.assertNotIn("mermaid_code", form.fields)
        response = self.client.post(url, {"title": "Renamed", "kind": "architecture", "description": "", "tags_text": ""})
        self.assertRedirects(response, reverse("resources:diagram_detail", args=[diagram.pk]))
        diagram.refresh_from_db()
        self.assertEqual((diagram.title, diagram.kind), ("Renamed", "architecture"))

    def test_deleting_image_diagram_removes_the_stored_file(self):
        diagram = make_image_diagram(self.alice)
        storage, name = diagram.file.storage, diagram.file.name
        self.assertTrue(storage.exists(name))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("resources:diagram_delete", args=[diagram.pk]))
        self.assertFalse(Diagram.objects.filter(pk=diagram.pk).exists())
        self.assertFalse(storage.exists(name))

    def test_deleting_a_note_keeps_the_diagram(self):
        diagram = make_mermaid(self.alice)
        diagram.notes.add(self.alice_note)
        self.alice_note.delete()
        self.assertTrue(Diagram.objects.filter(pk=diagram.pk).exists())


class IntegrationTests(DiagramTestCase):
    def test_note_detail_lists_linked_diagrams_and_hides_archived(self):
        shown = make_mermaid(self.alice, title="Shown")
        hidden = make_mermaid(self.alice, title="Hidden", is_archived=True)
        shown.notes.add(self.alice_note)
        hidden.notes.add(self.alice_note)
        response = self.client.get(reverse("resources:note_detail", args=[self.alice_note.pk]))
        self.assertEqual([d.title for d in response.context["linked_diagrams"]], ["Shown"])

    def test_diagram_detail_shows_linked_notes(self):
        diagram = make_mermaid(self.alice)
        diagram.notes.add(self.alice_note)
        response = self.client.get(reverse("resources:diagram_detail", args=[diagram.pk]))
        self.assertEqual([n.title for n in response.context["linked_notes"]], ["Alice note"])

    def test_dashboard_counts_only_own_active_diagrams(self):
        make_mermaid(self.alice)
        make_mermaid(self.alice, title="Archived", is_archived=True)
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.context["stats"]["diagrams"], 1)