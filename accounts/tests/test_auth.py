from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()
STRONG_PASSWORD = "Str0ng-Passw0rd!x"


def make_user(email="asha@example.com", username="asha", password=STRONG_PASSWORD):
    return User.objects.create_user(email=email, username=username, password=password)


class RegistrationTests(TestCase):
    def test_register_creates_user_profile_and_logs_in(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "email": "Asha@Example.com",
                "username": "asha",
                "password1": STRONG_PASSWORD,
                "password2": STRONG_PASSWORD,
            },
        )
        self.assertRedirects(response, reverse("core:dashboard"))
        user = User.objects.get(email="asha@example.com")  # lowercase save hua
        self.assertTrue(hasattr(user, "profile"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_weak_password_is_rejected(self):
        response = self.client.post(
            reverse("accounts:register"),
            {"email": "a@example.com", "username": "a", "password1": "12345678", "password2": "12345678"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_duplicate_email_is_rejected_case_insensitively(self):
        make_user()
        response = self.client.post(
            reverse("accounts:register"),
            {
                "email": "ASHA@example.com",
                "username": "another",
                "password1": STRONG_PASSWORD,
                "password2": STRONG_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 1)


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_login_with_email(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "ASHA@example.com", "password": STRONG_PASSWORD},
        )
        self.assertRedirects(response, reverse("core:dashboard"))

    def test_wrong_password_does_not_log_in(self):
        response = self.client.post(
            reverse("accounts:login"), {"username": "asha@example.com", "password": "wrong"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.client.post(reverse("accounts:logout"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("core:dashboard"))
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={reverse('core:dashboard')}"
        )


class UserModelTests(TestCase):
    def test_superuser_gets_administrator_role(self):
        admin_user = User.objects.create_superuser(
            email="root@example.com", username="root", password=STRONG_PASSWORD
        )
        self.assertTrue(admin_user.is_platform_admin)
        self.assertTrue(admin_user.is_staff)

    def test_regular_user_has_user_role_and_profile(self):
        user = make_user()
        self.assertEqual(user.role, User.Role.USER)
        self.assertEqual(user.profile.daily_study_goal_minutes, 60)

    def test_profile_page_loads_for_owner(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)