from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from learning.models import Course, Subject, Topic
from planner.models import Roadmap, RoadmapStep, StudyGoal, StudyTask
from planner.services.overview import get_plan
from planner.services.roadmaps import create_task_from_step
from planner.services.tasks import active_reminders, set_task_status

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def make_task(owner, title="Task", **extra):
    return StudyTask.objects.create(owner=owner, title=title, **extra)


def task_data(**overrides):
    data = {
        "title": "Read chapter 1", "notes": "", "priority": 2, "status": "todo",
        "due_date": "", "estimated_minutes": "", "remind_at": "",
    }
    data.update(overrides)
    return data


class PlannerTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.today = timezone.localdate()
        self.bob_task = make_task(self.bob, "Bob task")
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_goal = StudyGoal.objects.create(owner=self.bob, title="Bob goal", period="weekly", period_start=self.today)
        self.client.force_login(self.alice)


class TaskModelTests(PlannerTestCase):
    def test_completed_at_follows_status(self):
        task = make_task(self.alice)
        self.assertIsNone(task.completed_at)
        task.status = "done"
        task.save()
        self.assertIsNotNone(task.completed_at)
        stamp = task.completed_at
        task.title = "Renamed"
        task.save()
        self.assertEqual(task.completed_at, stamp)  # done task edit karne par time nahi badalta
        task.status = "todo"
        task.save()
        self.assertIsNone(task.completed_at)

    def test_completed_at_is_synced_even_with_update_fields(self):
        task = make_task(self.alice)
        task.status = "done"
        task.save(update_fields=["status"])
        task.refresh_from_db()
        self.assertIsNotNone(task.completed_at)

    def test_overdue_and_due_today_flags(self):
        yesterday = make_task(self.alice, due_date=self.today - timedelta(days=1))
        today = make_task(self.alice, due_date=self.today)
        no_due = make_task(self.alice)
        done = make_task(self.alice, due_date=self.today - timedelta(days=1), status="done")
        self.assertTrue(yesterday.is_overdue)
        self.assertFalse(yesterday.is_due_today)
        self.assertTrue(today.is_due_today)
        self.assertFalse(today.is_overdue)
        self.assertFalse(no_due.is_overdue)
        self.assertFalse(done.is_overdue)

    def test_clean_rejects_other_users_links(self):
        for extra in ({"goal": self.bob_goal}, {"subject": self.bob_subject}):
            task = StudyTask(owner=self.alice, title="x", **extra)
            with self.assertRaises(ValidationError):
                task.full_clean()


class StatusServiceTests(PlannerTestCase):
    def test_invalid_status_is_rejected(self):
        with self.assertRaises(ValueError):
            set_task_status(make_task(self.alice), "bogus")

    def test_status_change_syncs_the_roadmap_step(self):
        roadmap = Roadmap.objects.create(owner=self.alice, title="R")
        step = RoadmapStep.objects.create(owner=self.alice, roadmap=roadmap, title="S", order=1)
        task, created = create_task_from_step(step)
        self.assertTrue(created)
        set_task_status(task, "done")
        step.refresh_from_db()
        self.assertTrue(step.is_completed)
        self.assertIsNotNone(step.completed_at)
        set_task_status(task, "in_progress")
        step.refresh_from_db()
        self.assertFalse(step.is_completed)
        self.assertIsNone(step.completed_at)


class ReminderTests(PlannerTestCase):
    def test_active_reminders(self):
        now = timezone.now()
        due = make_task(self.alice, "due", remind_at=now - timedelta(minutes=5))
        make_task(self.alice, "future", remind_at=now + timedelta(hours=1))
        make_task(self.alice, "dismissed", remind_at=now - timedelta(hours=1), reminder_dismissed=True)
        make_task(self.alice, "done", remind_at=now - timedelta(hours=1), status="done")
        make_task(self.alice, "none")
        make_task(self.bob, "bobs", remind_at=now - timedelta(hours=1))
        self.assertEqual(list(active_reminders(self.alice)), [due])

    def test_dismiss_endpoint(self):
        task = make_task(self.alice, remind_at=timezone.now() - timedelta(hours=1))
        self.assertTrue(task.reminder_active)
        self.client.post(reverse("planner:task_dismiss_reminder", args=[task.pk]))
        task.refresh_from_db()
        self.assertTrue(task.reminder_dismissed)
        self.assertFalse(task.reminder_active)

    def test_changing_the_reminder_time_reactivates_it(self):
        base = (timezone.now() - timedelta(hours=2)).replace(second=0, microsecond=0)
        task = make_task(self.alice, remind_at=base, reminder_dismissed=True)
        url = reverse("planner:task_update", args=[task.pk])
        same = timezone.localtime(base).strftime("%Y-%m-%dT%H:%M")
        self.client.post(url, task_data(remind_at=same))
        task.refresh_from_db()
        self.assertTrue(task.reminder_dismissed)  # time wahi: dismiss bana rehta hai
        later = timezone.localtime(base + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(url, task_data(remind_at=later))
        task.refresh_from_db()
        self.assertFalse(task.reminder_dismissed)  # naya time: dobara active


class PlanTests(PlannerTestCase):
    def test_plan_buckets_and_counts(self):
        t = self.today
        make_task(self.alice, "overdue", due_date=t - timedelta(days=1))
        make_task(self.alice, "today", due_date=t)
        make_task(self.alice, "tomorrow", due_date=t + timedelta(days=1))
        make_task(self.alice, "edge", due_date=t + timedelta(days=7))
        make_task(self.alice, "far", due_date=t + timedelta(days=8))
        make_task(self.alice, "inbox")
        make_task(self.alice, "done overdue", due_date=t - timedelta(days=2), status="done")
        plan = get_plan(self.alice)
        self.assertEqual([task.title for task in plan["overdue"]], ["overdue"])
        self.assertEqual([task.title for task in plan["due_today"]], ["today"])
        self.assertEqual([task.title for task in plan["upcoming"]], ["tomorrow", "edge"])
        self.assertEqual(
            (plan["overdue_count"], plan["due_today_count"], plan["upcoming_count"], plan["unscheduled_count"]),
            (1, 1, 2, 1),
        )
        self.assertEqual(plan["completed_this_week"], 1)

    def test_limits_cut_the_list_but_not_the_count(self):
        for index in range(3):
            make_task(self.alice, f"late {index}", due_date=self.today - timedelta(days=1))
        plan = get_plan(self.alice, overdue_limit=1)
        self.assertEqual((len(plan["overdue"]), plan["overdue_count"]), (1, 3))

    def test_other_users_tasks_are_excluded(self):
        make_task(self.bob, "bob late", due_date=self.today - timedelta(days=1))
        self.assertEqual(get_plan(self.alice)["overdue_count"], 0)


class TaskCrudTests(PlannerTestCase):
    url = reverse("planner:task_create")

    def test_create_task(self):
        response = self.client.post(
            self.url, task_data(priority=3, due_date=self.today.isoformat(), estimated_minutes=45)
        )
        task = StudyTask.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("planner:task_list"))
        self.assertEqual((task.priority, task.due_date, task.estimated_minutes, task.status), (3, self.today, 45, "todo"))

    def test_create_task_linked_to_own_goal(self):
        goal = StudyGoal.objects.create(owner=self.alice, title="Mine", period="weekly", period_start=self.today)
        self.client.post(self.url, task_data(goal=goal.pk))
        self.assertEqual(StudyTask.objects.get(owner=self.alice).goal, goal)

    def test_choosing_a_topic_fills_course_and_subject(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        course = Course.objects.create(owner=self.alice, subject=subject, title="Django")
        topic = Topic.objects.create(owner=self.alice, course=course, title="ORM")
        self.client.post(self.url, task_data(topic=topic.pk))
        task = StudyTask.objects.get(owner=self.alice)
        self.assertEqual((task.course, task.subject), (course, subject))

    def test_invalid_input_is_rejected(self):
        cases = [
            task_data(title="  "), task_data(estimated_minutes=0), task_data(estimated_minutes=1441),
            task_data(priority=9), task_data(status="bogus"), task_data(due_date="2026-13-45"),
            task_data(notes="x" * 2001),
            task_data(subject=self.bob_subject.pk),  # dusre ka subject
            task_data(goal=self.bob_goal.pk),  # dusre ka goal
        ]
        for data in cases:
            self.assertEqual(self.client.post(self.url, data).status_code, 200, data)
        self.assertFalse(StudyTask.objects.filter(owner=self.alice).exists())

    def test_form_is_prefilled_from_query_string(self):
        goal = StudyGoal.objects.create(owner=self.alice, title="Mine", period="weekly", period_start=self.today)
        response = self.client.get(self.url, {"goal": goal.pk, "due": "2026-12-25"})
        self.assertEqual(response.context["form"].initial["goal"], goal.pk)
        self.assertEqual(response.context["form"].initial["due_date"], date(2026, 12, 25))
        response = self.client.get(self.url, {"goal": self.bob_goal.pk})  # dusre ka goal ignore
        self.assertNotIn("goal", response.context["form"].initial)

    def test_next_parameter_is_honoured_only_for_local_urls(self):
        response = self.client.post(self.url + "?next=/planner/calendar/", task_data())
        self.assertRedirects(response, "/planner/calendar/")
        response = self.client.post(self.url + "?next=https://evil.example.com/", task_data(title="Second"))
        self.assertRedirects(response, reverse("planner:task_list"))

    def test_edit_and_delete(self):
        task = make_task(self.alice, "Old")
        url = reverse("planner:task_update", args=[task.pk])
        self.client.post(url, task_data(title="New", priority=1, status="in_progress"))
        task.refresh_from_db()
        self.assertEqual((task.title, task.priority, task.status), ("New", 1, "in_progress"))
        self.client.post(reverse("planner:task_delete", args=[task.pk]))
        self.assertFalse(StudyTask.objects.filter(pk=task.pk).exists())

    def test_other_users_task_is_never_accessible(self):
        pk = self.bob_task.pk
        for name in ("task_update", "task_delete"):
            self.assertEqual(self.client.get(reverse(f"planner:{name}", args=[pk])).status_code, 404, name)
        for name, data in (
            ("task_update", task_data(title="Hacked")), ("task_delete", {}), ("task_complete", {}),
            ("task_status", {"status": "done"}), ("task_dismiss_reminder", {}),
        ):
            self.assertEqual(self.client.post(reverse(f"planner:{name}", args=[pk]), data).status_code, 404, name)
        self.bob_task.refresh_from_db()
        self.assertEqual((self.bob_task.title, self.bob_task.status), ("Bob task", "todo"))

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        url = reverse("planner:home")
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")


class TaskActionTests(PlannerTestCase):
    def test_complete_toggles_done_and_back(self):
        task = make_task(self.alice)
        url = reverse("planner:task_complete", args=[task.pk])
        self.client.post(url)
        task.refresh_from_db()
        self.assertEqual(task.status, "done")
        self.assertIsNotNone(task.completed_at)
        self.client.post(url)
        task.refresh_from_db()
        self.assertEqual((task.status, task.completed_at), ("todo", None))

    def test_status_action_and_validation(self):
        task = make_task(self.alice)
        url = reverse("planner:task_status", args=[task.pk])
        self.client.post(url, {"status": "in_progress"})
        task.refresh_from_db()
        self.assertEqual(task.status, "in_progress")
        self.assertEqual(self.client.post(url, {"status": "bogus"}).status_code, 400)

    def test_actions_require_post(self):
        task = make_task(self.alice)
        for name in ("task_complete", "task_status", "task_dismiss_reminder", "task_quick_add"):
            args = [] if name == "task_quick_add" else [task.pk]
            self.assertEqual(self.client.get(reverse(f"planner:{name}", args=args)).status_code, 405, name)

    def test_quick_add(self):
        url = reverse("planner:task_quick_add")
        response = self.client.post(url, {"title": "  Revise SQL  ", "priority": 3, "due_date": self.today.isoformat()})
        self.assertRedirects(response, reverse("planner:home"))
        task = StudyTask.objects.get(owner=self.alice)
        self.assertEqual((task.title, task.priority, task.due_date), ("Revise SQL", 3, self.today))
        self.client.post(url, {"title": "  ", "priority": 2})  # khaali title: kuch nahi banta
        self.assertEqual(StudyTask.objects.filter(owner=self.alice).count(), 1)

    def test_quick_add_next_goes_back_to_the_caller(self):
        response = self.client.post(
            reverse("planner:task_quick_add"), {"title": "X", "priority": 2, "next": "/planner/tasks/"}
        )
        self.assertRedirects(response, "/planner/tasks/")


class TaskListTests(PlannerTestCase):
    url = reverse("planner:task_list")

    def titles(self, response):
        return [task.title for task in response.context["tasks"]]

    def test_default_view_shows_open_tasks_ordered_by_due_date_then_priority(self):
        t = self.today
        make_task(self.alice, "A no due")
        make_task(self.alice, "B low", due_date=t + timedelta(days=1), priority=1)
        make_task(self.alice, "C high", due_date=t + timedelta(days=1), priority=3)
        make_task(self.alice, "D overdue", due_date=t - timedelta(days=1))
        make_task(self.alice, "E done", status="done")
        self.assertEqual(self.titles(self.client.get(self.url)), ["D overdue", "C high", "B low", "A no due"])

    def test_modes_and_counts(self):
        t = self.today
        make_task(self.alice, "late", due_date=t - timedelta(days=1))
        make_task(self.alice, "now", due_date=t)
        make_task(self.alice, "finished", status="done")
        self.assertEqual(self.titles(self.client.get(self.url, {"view": "overdue"})), ["late"])
        self.assertEqual(self.titles(self.client.get(self.url, {"view": "today"})), ["now"])
        self.assertEqual(self.titles(self.client.get(self.url, {"view": "done"})), ["finished"])
        self.assertEqual(len(self.client.get(self.url, {"view": "all"}).context["tasks"]), 3)
        counts = self.client.get(self.url).context["counts"]
        self.assertEqual((counts["open"], counts["overdue"], counts["today"], counts["done"], counts["total"]), (2, 1, 1, 1, 3))

    def test_filters(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        goal = StudyGoal.objects.create(owner=self.alice, title="G", period="weekly", period_start=self.today)
        make_task(self.alice, "Django ORM", priority=3, subject=subject, goal=goal, due_date=date(2026, 12, 20))
        make_task(self.alice, "Flask routes", priority=1)
        self.assertEqual(self.titles(self.client.get(self.url, {"q": "orm"})), ["Django ORM"])
        self.assertEqual(self.titles(self.client.get(self.url, {"priority": 3})), ["Django ORM"])
        self.assertEqual(self.titles(self.client.get(self.url, {"subject": subject.pk})), ["Django ORM"])
        self.assertEqual(self.titles(self.client.get(self.url, {"goal": goal.pk})), ["Django ORM"])
        self.assertEqual(self.titles(self.client.get(self.url, {"due": "2026-12-20"})), ["Django ORM"])
        self.assertEqual(len(self.client.get(self.url, {"due": "bogus"}).context["tasks"]), 2)  # galat date ignore

    def test_list_shows_only_own_tasks_and_ignores_other_users_ids(self):
        make_task(self.alice, "Mine")
        self.assertEqual(self.titles(self.client.get(self.url)), ["Mine"])
        self.assertEqual(self.titles(self.client.get(self.url, {"goal": self.bob_goal.pk})), [])


class CalendarTests(PlannerTestCase):
    url = reverse("planner:calendar")

    def cell(self, response, day):
        for week in response.context["calendar"]["weeks"]:
            for cell in week:
                if cell["date"] == day:
                    return cell
        return None

    def test_tasks_appear_on_their_due_date_and_are_capped(self):
        day = date(2026, 12, 15)
        for index in range(5):
            make_task(self.alice, f"T{index}", due_date=day)
        make_task(self.alice, "Nov edge", due_date=date(2026, 11, 30))
        make_task(self.alice, "October", due_date=date(2026, 10, 1))
        make_task(self.bob, "Bobs", due_date=day)
        response = self.client.get(self.url, {"month": "2026-12"})
        data = response.context["calendar"]
        self.assertEqual(data["title"], "December 2026")
        cell = self.cell(response, day)
        self.assertEqual((cell["total"], len(cell["tasks"]), cell["more"]), (5, 3, 2))
        edge = self.cell(response, date(2026, 11, 30))
        self.assertFalse(edge["in_month"])
        self.assertEqual([task.title for task in edge["tasks"]], ["Nov edge"])
        self.assertIsNone(self.cell(response, date(2026, 10, 1)))
        self.assertEqual((data["prev"], data["next"]), ("2026-11", "2027-01"))

    def test_done_tasks_are_listed_after_open_ones(self):
        day = date(2026, 12, 15)
        make_task(self.alice, "finished", due_date=day, status="done", priority=3)
        make_task(self.alice, "open", due_date=day, priority=1)
        cell = self.cell(self.client.get(self.url, {"month": "2026-12"}), day)
        self.assertEqual([task.title for task in cell["tasks"]], ["open", "finished"])

    def test_invalid_month_falls_back_to_the_current_month(self):
        response = self.client.get(self.url, {"month": "bogus"})
        self.assertEqual(response.context["calendar"]["title"], self.today.strftime("%B %Y"))
        self.assertTrue(response.context["calendar"]["is_current_month"])
        self.assertTrue(self.cell(response, self.today)["is_today"])


class HomeAndDashboardTests(PlannerTestCase):
    def test_home_page_shows_plan_and_reminders(self):
        make_task(self.alice, "Late one", due_date=self.today - timedelta(days=1))
        make_task(self.alice, "Remind me", remind_at=timezone.now() - timedelta(minutes=10))
        response = self.client.get(reverse("planner:home"))
        self.assertEqual(response.context["plan"]["overdue_count"], 1)
        self.assertEqual([task.title for task in response.context["reminders"]], ["Remind me"])
        self.assertContains(response, "1 reminder")

    def test_dashboard_shows_plan_reminders_and_current_goals(self):
        make_task(self.alice, "Due today", due_date=self.today)
        make_task(self.alice, "Remind me", remind_at=timezone.now() - timedelta(minutes=10))
        StudyGoal.objects.create(owner=self.alice, title="This week", period="weekly", period_start=self.today)
        StudyGoal.objects.create(owner=self.alice, title="Old", period="daily", period_start=self.today - timedelta(days=5))
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.context["plan"]["due_today_count"], 1)
        self.assertEqual(len(response.context["reminders"]), 1)
        self.assertEqual([goal.title for goal in response.context["current_goals"]], ["This week"])