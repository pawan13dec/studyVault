from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from learning.models import Subject
from planner.models import Roadmap, RoadmapStep, StudyTask

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def make_roadmap(owner, title="Python Roadmap", **extra):
    return Roadmap.objects.create(owner=owner, title=title, **extra)


def make_step(roadmap, title, order, **extra):
    return RoadmapStep.objects.create(owner=roadmap.owner, roadmap=roadmap, title=title, order=order, **extra)


def step_titles(roadmap):
    return list(roadmap.steps.order_by("order", "id").values_list("title", flat=True))


class RoadmapTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.today = timezone.localdate()
        self.subject = Subject.objects.create(owner=self.alice, name="Python")
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_roadmap = make_roadmap(self.bob, "Bob roadmap")
        self.bob_step = make_step(self.bob_roadmap, "Bob step", 1)
        self.client.force_login(self.alice)


class RoadmapCreateTests(RoadmapTestCase):
    url = reverse("planner:roadmap_create")

    def test_create_with_steps_from_text(self):
        response = self.client.post(
            self.url, {"title": "Python Roadmap", "description": "", "steps_text": "1. Python Basics\n2. OOP\n3) File Handling\n"}
        )
        roadmap = Roadmap.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("planner:roadmap_detail", args=[roadmap.pk]))
        self.assertEqual(list(roadmap.steps.values_list("title", "order")), [("Python Basics", 1), ("OOP", 2), ("File Handling", 3)])
        self.assertTrue(all(step.owner == self.alice for step in roadmap.steps.all()))

    def test_create_without_steps_and_with_subject(self):
        self.client.post(self.url, {"title": "Empty", "description": "", "subject": self.subject.pk, "steps_text": ""})
        roadmap = Roadmap.objects.get(owner=self.alice)
        self.assertEqual((roadmap.subject, roadmap.steps.count()), (self.subject, 0))

    def test_invalid_roadmaps_are_rejected(self):
        cases = [
            {"title": "  ", "steps_text": ""},
            {"title": "T", "subject": self.bob_subject.pk, "steps_text": ""},
            {"title": "T", "steps_text": "\n".join(f"Step {i}" for i in range(101))},
            {"title": "T", "steps_text": "x" * 201},
        ]
        for data in cases:
            self.assertEqual(self.client.post(self.url, data).status_code, 200, data)
        self.assertFalse(Roadmap.objects.filter(owner=self.alice).exists())

    def test_edit_roadmap_has_no_steps_field(self):
        roadmap = make_roadmap(self.alice, "Old")
        url = reverse("planner:roadmap_update", args=[roadmap.pk])
        self.assertNotIn("steps_text", self.client.get(url).context["form"].fields)
        self.client.post(url, {"title": "New", "description": "d"})
        roadmap.refresh_from_db()
        self.assertEqual(roadmap.title, "New")


class StepTests(RoadmapTestCase):
    def setUp(self):
        super().setUp()
        self.roadmap = make_roadmap(self.alice)
        self.s1 = make_step(self.roadmap, "S1", 1)
        self.s2 = make_step(self.roadmap, "S2", 2)
        self.s3 = make_step(self.roadmap, "S3", 3)

    def test_bulk_add_appends_steps_in_order(self):
        url = reverse("planner:step_add", args=[self.roadmap.pk])
        response = self.client.post(url, {"steps_text": "- S4\n5. S5"})
        self.assertRedirects(response, reverse("planner:roadmap_detail", args=[self.roadmap.pk]))
        self.assertEqual(step_titles(self.roadmap), ["S1", "S2", "S3", "S4", "S5"])
        self.assertEqual(list(self.roadmap.steps.order_by("order").values_list("order", flat=True)), [1, 2, 3, 4, 5])

    def test_bulk_add_respects_the_limit_and_blank_input(self):
        url = reverse("planner:step_add", args=[self.roadmap.pk])
        self.client.post(url, {"steps_text": "\n".join(f"Extra {i}" for i in range(98))})  # 3 + 98 = 101
        self.client.post(url, {"steps_text": "  \n- \n"})
        self.assertEqual(self.roadmap.steps.count(), 3)

    def test_toggle_step(self):
        url = reverse("planner:step_toggle", args=[self.s1.pk])
        self.client.post(url)
        self.s1.refresh_from_db()
        self.assertTrue(self.s1.is_completed)
        self.assertIsNotNone(self.s1.completed_at)
        self.client.post(url)
        self.s1.refresh_from_db()
        self.assertEqual((self.s1.is_completed, self.s1.completed_at), (False, None))

    def test_move_steps(self):
        self.client.post(reverse("planner:step_move", args=[self.s3.pk]), {"direction": "up"})
        self.assertEqual(step_titles(self.roadmap), ["S1", "S3", "S2"])
        self.client.post(reverse("planner:step_move", args=[self.s1.pk]), {"direction": "up"})  # pehle se top par
        self.assertEqual(step_titles(self.roadmap), ["S1", "S3", "S2"])
        self.client.post(reverse("planner:step_move", args=[self.s1.pk]), {"direction": "down"})
        self.assertEqual(step_titles(self.roadmap), ["S3", "S1", "S2"])
        response = self.client.post(reverse("planner:step_move", args=[self.s1.pk]), {"direction": "left"})
        self.assertEqual(response.status_code, 400)

    def test_edit_and_delete_step(self):
        url = reverse("planner:step_update", args=[self.s1.pk])
        response = self.client.post(url, {"title": "Renamed", "target_date": "2026-12-31", "notes": "note"})
        self.assertRedirects(response, reverse("planner:roadmap_detail", args=[self.roadmap.pk]))
        self.s1.refresh_from_db()
        self.assertEqual((self.s1.title, self.s1.target_date.isoformat(), self.s1.notes), ("Renamed", "2026-12-31", "note"))
        self.client.post(reverse("planner:step_delete", args=[self.s1.pk]))
        self.assertEqual(step_titles(self.roadmap), ["S2", "S3"])

    def test_list_and_detail_progress(self):
        self.client.post(reverse("planner:step_toggle", args=[self.s1.pk]))
        listing = self.client.get(reverse("planner:roadmap_list")).context["roadmaps"]
        self.assertEqual([(r.step_count, r.done_step_count, r.progress_percent) for r in listing], [(3, 1, 33)])
        detail = self.client.get(reverse("planner:roadmap_detail", args=[self.roadmap.pk]))
        self.assertEqual(detail.context["roadmap"].progress_percent, 33)
        self.assertEqual([step.title for step in detail.context["steps"]], ["S1", "S2", "S3"])


class StepToTaskTests(RoadmapTestCase):
    def setUp(self):
        super().setUp()
        self.roadmap = make_roadmap(self.alice, subject=self.subject)
        self.step = make_step(self.roadmap, "Learn OOP", 1, target_date=self.today + timedelta(days=3))
        self.url = reverse("planner:step_to_task", args=[self.step.pk])

    def test_add_to_planner_creates_one_linked_task(self):
        self.client.post(self.url)
        task = StudyTask.objects.get(roadmap_step=self.step)
        self.assertEqual((task.title, task.due_date, task.subject, task.owner), ("Learn OOP", self.step.target_date, self.subject, self.alice))
        self.client.post(self.url)  # dobara: duplicate nahi
        self.assertEqual(StudyTask.objects.filter(roadmap_step=self.step).count(), 1)

    def test_completing_the_task_completes_the_step_and_reopening_reopens_it(self):
        self.client.post(self.url)
        task = StudyTask.objects.get(roadmap_step=self.step)
        complete = reverse("planner:task_complete", args=[task.pk])
        self.client.post(complete)
        self.step.refresh_from_db()
        self.assertTrue(self.step.is_completed)
        self.client.post(complete)
        self.step.refresh_from_db()
        self.assertFalse(self.step.is_completed)

    def test_step_that_is_already_done_creates_a_done_task(self):
        self.client.post(reverse("planner:step_toggle", args=[self.step.pk]))
        self.client.post(self.url)
        self.assertEqual(StudyTask.objects.get(roadmap_step=self.step).status, "done")

    def test_deleting_either_side_keeps_the_other(self):
        self.client.post(self.url)
        task = StudyTask.objects.get(roadmap_step=self.step)
        self.client.post(reverse("planner:task_delete", args=[task.pk]))
        self.assertTrue(RoadmapStep.objects.filter(pk=self.step.pk).exists())
        self.client.post(self.url)  # task dobara ban sakta hai
        task = StudyTask.objects.get(roadmap_step=self.step)
        self.client.post(reverse("planner:step_delete", args=[self.step.pk]))
        task.refresh_from_db()
        self.assertIsNone(task.roadmap_step)

    def test_deleting_a_roadmap_keeps_tasks_created_from_its_steps(self):
        self.client.post(self.url)
        self.client.post(reverse("planner:roadmap_delete", args=[self.roadmap.pk]))
        self.assertEqual(StudyTask.objects.filter(owner=self.alice).count(), 1)


class RoadmapOwnershipTests(RoadmapTestCase):
    def test_other_users_roadmap_and_steps_are_never_accessible(self):
        for name in ("roadmap_detail", "roadmap_update", "roadmap_delete"):
            self.assertEqual(self.client.get(reverse(f"planner:{name}", args=[self.bob_roadmap.pk])).status_code, 404, name)
        for name in ("step_update", "step_delete"):
            self.assertEqual(self.client.get(reverse(f"planner:{name}", args=[self.bob_step.pk])).status_code, 404, name)
        posts = [
            ("step_add", self.bob_roadmap.pk, {"steps_text": "hack"}),
            ("step_toggle", self.bob_step.pk, {}),
            ("step_move", self.bob_step.pk, {"direction": "up"}),
            ("step_to_task", self.bob_step.pk, {}),
            ("roadmap_delete", self.bob_roadmap.pk, {}),
        ]
        for name, pk, data in posts:
            self.assertEqual(self.client.post(reverse(f"planner:{name}", args=[pk]), data).status_code, 404, name)
        self.assertEqual(self.bob_roadmap.steps.count(), 1)
        self.assertFalse(StudyTask.objects.filter(owner=self.alice).exists())

    def test_list_shows_only_own_roadmaps(self):
        make_roadmap(self.alice, "Mine")
        titles = [r.title for r in self.client.get(reverse("planner:roadmap_list")).context["roadmaps"]]
        self.assertEqual(titles, ["Mine"])

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        url = reverse("planner:roadmap_list")
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")