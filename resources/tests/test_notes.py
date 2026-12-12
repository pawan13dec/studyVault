import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from learning.models import Course, Subject, Topic
from resources.models import Note, NoteImage, Tag

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def make_note(owner, title="My note", content="<p>Body</p>", **extra):
    return Note.objects.create(owner=owner, title=title, content=content, **extra)


def note_data(**overrides):
    data = {
        "title": "Django ORM notes",
        "content": "<p>Hello <strong>world</strong></p>",
        "category": "concept",
        "revision_status": "not_reviewed",
        "tags_text": "",
    }
    data.update(overrides)
    return data


def make_png(name="photo.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), "red").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class NoteTestCase(TestCase):
    """Alice (logged in) aur Bob (dusra user) ka common setup."""

    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.subject = Subject.objects.create(owner=self.alice, name="Python")
        self.course = Course.objects.create(owner=self.alice, subject=self.subject, title="Django")
        self.topic = Topic.objects.create(owner=self.alice, course=self.course, title="Models")
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_note = make_note(self.bob, title="Bob secret")
        self.client.force_login(self.alice)


class NoteCreateTests(NoteTestCase):
    url = reverse("resources:note_create")

    def test_create_note_with_tags_sets_owner_and_plain_text(self):
        response = self.client.post(self.url, note_data(tags_text="Django, ORM , django"))
        note = Note.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("resources:note_detail", args=[note.pk]))
        self.assertEqual(note.plain_text, "Hello world")
        self.assertEqual(sorted(note.tags.values_list("name", flat=True)), ["django", "orm"])
        self.assertTrue(all(tag.owner_id == self.alice.pk for tag in note.tags.all()))

    def test_script_in_content_is_sanitized(self):
        self.client.post(self.url, note_data(content="<p>ok</p><script>alert(1)</script>"))
        note = Note.objects.get(owner=self.alice)
        self.assertNotIn("script", note.content)

    def test_model_save_sanitizes_even_without_the_form(self):
        note = make_note(self.alice, content='<p onclick="x()">hi</p><script>bad()</script>')
        self.assertNotIn("onclick", note.content)
        self.assertNotIn("script", note.content)

    def test_choosing_a_topic_fills_course_and_subject(self):
        self.client.post(self.url, note_data(topic=self.topic.pk))
        note = Note.objects.get(owner=self.alice)
        self.assertEqual(note.course, self.course)
        self.assertEqual(note.subject, self.subject)

    def test_cannot_link_another_users_subject(self):
        response = self.client.post(self.url, note_data(subject=self.bob_subject.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Note.objects.filter(owner=self.alice).exists())

    def test_mismatched_subject_and_course_is_rejected(self):
        other = Subject.objects.create(owner=self.alice, name="SQL")
        response = self.client.post(self.url, note_data(subject=other.pk, course=self.course.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Note.objects.filter(owner=self.alice).exists())

    def test_model_clean_rejects_another_users_subject(self):
        note = Note(owner=self.alice, title="x", subject=self.bob_subject)
        with self.assertRaises(ValidationError):
            note.full_clean()

    def test_create_form_prefills_from_query_string(self):
        response = self.client.get(self.url, {"topic": self.topic.pk})
        self.assertEqual(response.context["form"].initial["topic"], self.topic.pk)


class NoteListTests(NoteTestCase):
    url = reverse("resources:note_list")

    def titles(self, response):
        return [note.title for note in response.context["notes"]]

    def test_list_shows_only_own_notes(self):
        make_note(self.alice, title="Mine")
        self.assertEqual(self.titles(self.client.get(self.url)), ["Mine"])

    def test_search_matches_content_text(self):
        make_note(self.alice, title="Django ORM", content="<p>QuerySets are lazy</p>")
        make_note(self.alice, title="Flask", content="<p>Routes</p>")
        self.assertEqual(self.titles(self.client.get(self.url, {"q": "lazy"})), ["Django ORM"])

    def test_search_does_not_match_html_tags(self):
        make_note(self.alice, title="Bold", content="<p><strong>text</strong></p>")
        self.assertEqual(self.titles(self.client.get(self.url, {"q": "strong"})), [])

    def test_filter_by_subject(self):
        make_note(self.alice, title="In subject", subject=self.subject)
        make_note(self.alice, title="No subject")
        response = self.client.get(self.url, {"subject": self.subject.pk})
        self.assertEqual(self.titles(response), ["In subject"])

    def test_filter_by_tag_and_other_users_tag_returns_nothing(self):
        tagged = make_note(self.alice, title="Tagged")
        make_note(self.alice, title="Plain")
        tag = Tag.objects.create(owner=self.alice, name="django")
        tagged.tags.add(tag)
        self.assertEqual(self.titles(self.client.get(self.url, {"tag": tag.pk})), ["Tagged"])

        bob_tag = Tag.objects.create(owner=self.bob, name="secret")
        self.bob_note.tags.add(bob_tag)
        self.assertEqual(self.titles(self.client.get(self.url, {"tag": bob_tag.pk})), [])

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        self.assertRedirects(
            self.client.get(self.url), f"{reverse('accounts:login')}?next={self.url}"
        )


class NoteDetailUpdateDeleteTests(NoteTestCase):
    def test_other_users_note_pages_return_404(self):
        for name in ("note_detail", "note_update", "note_delete"):
            url = reverse(f"resources:{name}", args=[self.bob_note.pk])
            self.assertEqual(self.client.get(url).status_code, 404, name)
        self.assertEqual(
            self.client.post(reverse("resources:note_delete", args=[self.bob_note.pk])).status_code, 404
        )
        self.assertTrue(Note.objects.filter(pk=self.bob_note.pk).exists())

    def test_update_bumps_version(self):
        note = make_note(self.alice, title="Old")
        url = reverse("resources:note_update", args=[note.pk])
        response = self.client.post(url, note_data(title="New", loaded_version=note.version))
        self.assertRedirects(response, reverse("resources:note_detail", args=[note.pk]))
        note.refresh_from_db()
        self.assertEqual((note.title, note.version), ("New", 2))

    def test_stale_version_is_rejected(self):
        note = make_note(self.alice, title="Old")
        url = reverse("resources:note_update", args=[note.pk])
        self.client.post(url, note_data(title="First save", loaded_version=1))
        response = self.client.post(url, note_data(title="Stale save", loaded_version=1))
        self.assertEqual(response.status_code, 200)
        note.refresh_from_db()
        self.assertEqual(note.title, "First save")

    def test_delete_own_note(self):
        note = make_note(self.alice)
        self.client.post(reverse("resources:note_delete", args=[note.pk]))
        self.assertFalse(Note.objects.filter(pk=note.pk).exists())


class NoteQuickActionTests(NoteTestCase):
    def test_toggle_flags_and_archive_hides_note_from_default_list(self):
        note = make_note(self.alice)
        for action, field in (
            ("important", "is_important"),
            ("bookmark", "is_bookmarked"),
            ("archive", "is_archived"),
        ):
            response = self.client.post(reverse("resources:note_toggle", args=[note.pk, action]))
            self.assertEqual(response.status_code, 302)
            note.refresh_from_db()
            self.assertTrue(getattr(note, field), field)
        list_url = reverse("resources:note_list")
        self.assertEqual(len(self.client.get(list_url).context["notes"]), 0)
        self.assertEqual(len(self.client.get(list_url, {"view": "archived"}).context["notes"]), 1)

    def test_toggle_twice_returns_to_original(self):
        note = make_note(self.alice)
        url = reverse("resources:note_toggle", args=[note.pk, "bookmark"])
        self.client.post(url)
        self.client.post(url)
        note.refresh_from_db()
        self.assertFalse(note.is_bookmarked)

    def test_unknown_toggle_action_returns_404(self):
        note = make_note(self.alice)
        url = reverse("resources:note_toggle", args=[note.pk, "owner"])
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_toggle_requires_post(self):
        note = make_note(self.alice)
        url = reverse("resources:note_toggle", args=[note.pk, "important"])
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_cannot_toggle_another_users_note(self):
        url = reverse("resources:note_toggle", args=[self.bob_note.pk, "important"])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.bob_note.refresh_from_db()
        self.assertFalse(self.bob_note.is_important)

    def test_external_next_url_is_ignored(self):
        note = make_note(self.alice)
        url = reverse("resources:note_toggle", args=[note.pk, "important"])
        response = self.client.post(url, {"next": "https://evil.example.com/"})
        self.assertRedirects(response, reverse("resources:note_detail", args=[note.pk]))

    def test_revision_status_update_and_validation(self):
        note = make_note(self.alice)
        url = reverse("resources:note_revision", args=[note.pk])
        self.client.post(url, {"status": "needs_revision"})
        note.refresh_from_db()
        self.assertEqual(note.revision_status, "needs_revision")
        self.assertEqual(self.client.post(url, {"status": "bogus"}).status_code, 400)

    def test_cannot_change_revision_of_another_users_note(self):
        url = reverse("resources:note_revision", args=[self.bob_note.pk])
        self.assertEqual(self.client.post(url, {"status": "revised"}).status_code, 404)


class DashboardNotesTests(NoteTestCase):
    def test_dashboard_counts_only_own_active_notes(self):
        make_note(self.alice, title="Mine")
        make_note(self.alice, title="Archived", is_archived=True)
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.context["stats"]["notes"], 1)
        self.assertEqual([n.title for n in response.context["recent_notes"]], ["Mine"])


TEMP_MEDIA = tempfile.mkdtemp(prefix="studyvault_test_media_")


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class NoteImageTests(NoteTestCase):
    """Test uploads real media/ folder ki jagah temporary folder mein jati hain."""

    upload_url = reverse("resources:note_image_upload")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def test_upload_then_only_owner_can_view(self):
        response = self.client.post(self.upload_url, {"upload": make_png()})
        self.assertEqual(response.status_code, 200)
        image = NoteImage.objects.get(owner=self.alice)
        url = response.json()["url"]
        self.assertEqual(url, reverse("resources:note_image", args=[image.uuid]))
        self.assertTrue(image.image.name.endswith(".png"))

        served = self.client.get(url)
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served["Content-Type"], "image/png")
        served.close()

        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_image_upload_is_rejected(self):
        fake = SimpleUploadedFile("notes.txt", b"not an image", content_type="text/plain")
        response = self.client.post(self.upload_url, {"upload": fake})
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())
        self.assertFalse(NoteImage.objects.exists())

    def test_dangerous_extension_is_rejected(self):
        response = self.client.post(self.upload_url, {"upload": make_png("shell.php")})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(NoteImage.objects.exists())

    def test_upload_requires_post(self):
        self.assertEqual(self.client.get(self.upload_url).status_code, 405)