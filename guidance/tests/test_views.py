from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from assessments.models import QuizAttempt
from guidance.models import GuidanceRun, MLRecommendation
from guidance.services.recommendations import refresh_recommendations
from guidance.tests.helpers import WorldMixin

Kind = MLRecommendation.Kind
Status = MLRecommendation.Status


class GuidanceViewTests(WorldMixin, TestCase):
    url = reverse("guidance:home")

    def setUp(self):
        super().setUp()
        self.client.force_login(self.alice)

    def test_first_visit_generates_insights_and_shows_them(self):
        self.build_world()
        response = self.client.get(self.url)
        self.assertEqual(GuidanceRun.objects.filter(owner=self.alice).count(), 1)
        self.assertEqual(len(response.context["weak"]), 1)
        self.assertEqual(len(response.context["revise"]), 1)
        self.assertContains(response, "Models")
        self.assertContains(response, "below the pass mark")
        self.assertContains(response, "Take a quiz")

    def test_later_visits_do_not_recompute(self):
        self.build_world()
        self.client.get(self.url)
        self.client.get(self.url)
        self.assertEqual(GuidanceRun.objects.filter(owner=self.alice).count(), 1)

    def test_empty_account_shows_not_enough_data(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Not enough data yet")
        self.assertEqual(GuidanceRun.objects.filter(owner=self.alice).count(), 1)

    def test_unlinked_items_are_flagged_on_the_page(self):
        QuizAttempt.objects.create(owner=self.alice, quiz_title="Q", status="submitted", score_percent=Decimal(40), submitted_at=self.now)
        self.assertContains(self.client.get(self.url), "no subject or topic")

    def test_refresh_button_recomputes(self):
        self.client.get(self.url)
        self.build_world()
        response = self.client.post(reverse("guidance:refresh"), follow=True)
        self.assertEqual(GuidanceRun.objects.filter(owner=self.alice).count(), 2)
        self.assertEqual(len(response.context["weak"]), 1)
        self.assertTrue(any("1 weak area" in str(message) for message in response.context["messages"]))

    def test_dismiss_hides_the_recommendation(self):
        self.build_world()
        self.client.get(self.url)
        weak = MLRecommendation.objects.get(owner=self.alice, kind=Kind.WEAK_TOPIC)
        response = self.client.post(reverse("guidance:dismiss", args=[weak.pk]))
        self.assertRedirects(response, self.url)
        weak.refresh_from_db()
        self.assertEqual(weak.status, Status.DISMISSED)
        self.assertEqual(len(self.client.get(self.url).context["weak"]), 0)

    def test_other_users_recommendation_cannot_be_dismissed(self):
        self.build_world()
        refresh_recommendations(self.alice, self.now)
        weak = MLRecommendation.objects.get(owner=self.alice, kind=Kind.WEAK_TOPIC)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse("guidance:dismiss", args=[weak.pk])).status_code, 404)
        weak.refresh_from_db()
        self.assertEqual(weak.status, Status.ACTIVE)

    def test_page_shows_only_own_recommendations(self):
        self.build_world()
        refresh_recommendations(self.alice, self.now)
        self.client.force_login(self.bob)
        response = self.client.get(self.url)
        self.assertEqual((len(response.context["weak"]), len(response.context["revise"])), (0, 0))
        self.assertNotContains(response, "Models")

    def test_actions_require_post(self):
        self.build_world()
        refresh_recommendations(self.alice, self.now)
        weak = MLRecommendation.objects.get(owner=self.alice, kind=Kind.WEAK_TOPIC)
        self.assertEqual(self.client.get(reverse("guidance:refresh")).status_code, 405)
        self.assertEqual(self.client.get(reverse("guidance:dismiss", args=[weak.pk])).status_code, 405)

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{reverse('accounts:login')}?next={self.url}")

    def test_dashboard_widget(self):
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.context["guidance"], {"items": [], "has_run": False})
        self.assertContains(response, "Guidance appears as you take quizzes")
        self.build_world()
        refresh_recommendations(self.alice, self.now)
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(len(response.context["guidance"]["items"]), 2)
        self.assertContains(response, "Recommended for you")
        self.assertContains(response, "Weak area") 