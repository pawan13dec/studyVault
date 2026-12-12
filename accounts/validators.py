from django.core.exceptions import ValidationError

MAX_PROFILE_PICTURE_BYTES = 2 * 1024 * 1024  # 2 MB


def validate_profile_picture_size(file):
    if file.size > MAX_PROFILE_PICTURE_BYTES:
        raise ValidationError("Profile picture must be 2 MB or smaller.")