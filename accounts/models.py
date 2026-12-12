import uuid
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models

from core.models import TimeStampedModel

from .validators import validate_profile_picture_size


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, username, password, **extra_fields):
        if not email:
            raise ValueError("The email address must be set.")
        if not username:
            raise ValueError("The username must be set.")
        email = self.normalize_email(email).lower()
        username = self.model.normalize_username(username)
        user = self.model(email=email, username=username, **extra_fields)
        user.set_password(password)  # hash hota hai, plain text kabhi save nahi
        user.save(using=self._db)
        return user

    def create_user(self, email, username, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, username, password, **extra_fields)

    def create_superuser(self, email, username, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", self.model.Role.ADMINISTRATOR)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("Superuser must have is_staff=True and is_superuser=True.")
        return self._create_user(email, username, password, **extra_fields)


class User(AbstractUser):
    """Custom user: email se login, username display ke liye."""

    class Role(models.TextChoices):
        USER = "user", "User"
        ADMINISTRATOR = "administrator", "Administrator"

    email = models.EmailField("email address", unique=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.USER)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]  # createsuperuser mein email ke alawa yeh poochega

    objects = UserManager()

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()  # case-insensitive uniqueness
        super().save(*args, **kwargs)

    @property
    def is_platform_admin(self) -> bool:
        return self.role == self.Role.ADMINISTRATOR

    def __str__(self):
        return self.email


def profile_picture_upload_to(instance, filename):
    """User-wise folder + random filename (guess karne layak URL nahi)."""
    extension = Path(filename).suffix.lower()
    return f"profile_pictures/user_{instance.user_id}/{uuid.uuid4().hex}{extension}"


class UserProfile(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    profile_picture = models.ImageField(
        upload_to=profile_picture_upload_to,
        blank=True,
        # SVG jaan-bujhkar allowed nahi (XSS risk).
        validators=[
            FileExtensionValidator(["jpg", "jpeg", "png", "webp"]),
            validate_profile_picture_size,
        ],
    )
    bio = models.TextField(max_length=500, blank=True)
    daily_study_goal_minutes = models.PositiveSmallIntegerField(
        default=60, validators=[MinValueValidator(5), MaxValueValidator(1440)]
    )

    def __str__(self):
        return f"Profile of {self.user}"