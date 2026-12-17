"""Notes aur Materials dono ke forms ka shared code."""
from django import forms
from django.core.exceptions import ValidationError

from learning.models import Course, Subject, Topic

from .services.notes import MAX_TAG_LENGTH, MAX_TAGS_PER_NOTE, parse_tag_names


def tags_field() -> forms.CharField:
    return forms.CharField(
        label="Tags",
        required=False,
        max_length=500,
        help_text="Comma separated, e.g. django, orm, interview",
    )


class LearningLinksFormMixin:
    """subject / course / topic dropdowns (sirf owner ke apne) aur unki consistency."""

    def setup_learning_links(self, owner):
        self.fields["subject"].queryset = Subject.objects.filter(owner=owner)
        self.fields["course"].queryset = Course.objects.filter(owner=owner).select_related("subject")
        self.fields["topic"].queryset = Topic.objects.filter(owner=owner).select_related("course")
        self.fields["course"].label_from_instance = lambda course: f"{course.subject.name} › {course.title}"
        self.fields["topic"].label_from_instance = lambda topic: f"{topic.course.title} › {topic.title}"
        for name in ("subject", "course", "topic"):
            self.fields[name].empty_label = "— None —"

    def resolve_learning_links(self, cleaned):
        """Topic -> course -> subject chain consistent rakho.

        User sabse specific cheez chune (topic), upar ke levels khud bhar jate hain.
        Conflicting selection par error.
        """
        subject = cleaned.get("subject")
        course = cleaned.get("course")
        topic = cleaned.get("topic")

        if topic is not None:
            if course is not None and course.pk != topic.course_id:
                self.add_error("topic", "This topic does not belong to the selected course.")
                return cleaned
            course = topic.course
        if course is not None:
            if subject is not None and subject.pk != course.subject_id:
                self.add_error("course", "This course does not belong to the selected subject.")
                return cleaned
            subject = course.subject
        cleaned["subject"] = subject
        cleaned["course"] = course
        return cleaned


class TagsFormMixin:
    """`tags_text` field ke liye validation. Field har form mein `tags_text = tags_field()` se banta hai."""

    def init_tags_initial(self):
        if self.instance.pk:
            self.fields["tags_text"].initial = ", ".join(tag.name for tag in self.instance.tags.all())

    def clean_tags_text(self):
        names = parse_tag_names(self.cleaned_data.get("tags_text", ""))
        if len(names) > MAX_TAGS_PER_NOTE:
            raise ValidationError(f"Use at most {MAX_TAGS_PER_NOTE} tags.")
        if any(len(name) > MAX_TAG_LENGTH for name in names):
            raise ValidationError(f"Each tag must be {MAX_TAG_LENGTH} characters or fewer.")
        return names  # list return hoti hai (string nahi)