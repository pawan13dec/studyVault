from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Q
from django.http import HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils.functional import cached_property
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .forms import CourseForm, SubjectForm, TopicForm
from .mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin
from .models import Course, Subject, Topic
from .services.management import (
    delete_course,
    delete_subject,
    move_topic,
    next_topic_order,
    toggle_topic_completion,
)
from .services.progress import (
    annotate_course_progress,
    annotate_subject_progress,
    attach_percent,
    percent,
)

FORM_TEMPLATE = "learning/form.html"
DELETE_TEMPLATE = "learning/confirm_delete.html"


# --------------------------------------------------------------------------- Subjects
class SubjectListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = Subject
    template_name = "learning/subject_list.html"
    paginate_by = 9
    SORTS = {"name": "name", "newest": "-created_at", "oldest": "created_at"}

    def get_queryset(self):
        queryset = annotate_subject_progress(super().get_queryset())
        q = self.request.GET.get("q", "").strip()
        if q:
            queryset = queryset.filter(
                Q(name__icontains=q) | Q(description__icontains=q) | Q(learning_goal__icontains=q)
            )
        sort = self.request.GET.get("sort", "name")
        return queryset.order_by(self.SORTS.get(sort, "name"), "pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["subjects"] = attach_percent(context["page_obj"].object_list)
        context["sort"] = self.request.GET.get("sort", "name")
        return context


class SubjectDetailView(OwnerQuerysetMixin, DetailView):
    model = Subject
    template_name = "learning/subject_detail.html"
    context_object_name = "subject"

    def get_queryset(self):
        return annotate_subject_progress(super().get_queryset())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        subject = context["subject"]
        courses = annotate_course_progress(
            Course.objects.filter(owner=self.request.user, subject=subject)
        ).order_by("title")
        context["courses"] = attach_percent(courses)
        context["progress_percent"] = percent(subject.completed_topic_count, subject.topic_count)
        return context


class SubjectCreateView(LoginRequiredMixin, OwnerFormKwargsMixin, SuccessMessageMixin, CreateView):
    model = Subject
    form_class = SubjectForm
    template_name = FORM_TEMPLATE
    extra_context = {"heading": "New subject", "submit_label": "Create subject"}
    success_message = "Subject created."

    def get_success_url(self):
        return reverse("learning:subject_detail", args=[self.object.pk])


class SubjectUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, SuccessMessageMixin, UpdateView):
    model = Subject
    form_class = SubjectForm
    template_name = FORM_TEMPLATE
    extra_context = {"heading": "Edit subject", "submit_label": "Save changes"}
    success_message = "Subject updated."

    def get_success_url(self):
        return reverse("learning:subject_detail", args=[self.object.pk])


class SubjectDeleteView(OwnerQuerysetMixin, DeleteView):
    model = Subject
    template_name = DELETE_TEMPLATE
    success_url = reverse_lazy("learning:subject_list")
    extra_context = {
        "heading": "Delete subject",
        "warning": "All courses and topics inside this subject will also be deleted. This cannot be undone.",
    }

    def form_valid(self, form):
        name = self.object.name
        delete_subject(self.object)
        messages.success(self.request, f'Subject "{name}" was deleted.')
        return HttpResponseRedirect(self.get_success_url())


# --------------------------------------------------------------------------- Courses
class CourseListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = Course
    template_name = "learning/course_list.html"
    paginate_by = 10

    def get_queryset(self):
        queryset = annotate_course_progress(super().get_queryset().select_related("subject"))
        q = self.request.GET.get("q", "").strip()
        if q:
            queryset = queryset.filter(Q(title__icontains=q) | Q(description__icontains=q))
        subject_id = self.request.GET.get("subject", "")
        if subject_id.isdigit():
            # Queryset pehle se owner-filtered hai, to dusre ka subject ID empty result dega.
            queryset = queryset.filter(subject_id=int(subject_id))
        return queryset.order_by("subject__name", "title")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["courses"] = attach_percent(context["page_obj"].object_list)
        context["filter_subjects"] = Subject.objects.filter(owner=self.request.user)
        context["selected_subject"] = self.request.GET.get("subject", "")
        return context


class CourseDetailView(OwnerQuerysetMixin, DetailView):
    model = Course
    template_name = "learning/course_detail.html"
    context_object_name = "course"

    def get_queryset(self):
        return annotate_course_progress(super().get_queryset().select_related("subject"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        course = context["course"]
        context["topics"] = Topic.objects.filter(owner=self.request.user, course=course).order_by(
            "order", "id"
        )
        context["progress_percent"] = percent(course.completed_topic_count, course.topic_count)
        return context


class CourseCreateView(LoginRequiredMixin, OwnerFormKwargsMixin, SuccessMessageMixin, CreateView):
    model = Course
    form_class = CourseForm
    template_name = FORM_TEMPLATE
    extra_context = {"heading": "New course", "submit_label": "Create course"}
    success_message = "Course created."

    def get_initial(self):
        initial = super().get_initial()
        subject_id = self.request.GET.get("subject", "")
        if subject_id.isdigit() and Subject.objects.filter(
            owner=self.request.user, pk=int(subject_id)
        ).exists():
            initial["subject"] = int(subject_id)
        return initial

    def get_success_url(self):
        return reverse("learning:course_detail", args=[self.object.pk])


class CourseUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, SuccessMessageMixin, UpdateView):
    model = Course
    form_class = CourseForm
    template_name = FORM_TEMPLATE
    extra_context = {"heading": "Edit course", "submit_label": "Save changes"}
    success_message = "Course updated."

    def get_success_url(self):
        return reverse("learning:course_detail", args=[self.object.pk])


class CourseDeleteView(OwnerQuerysetMixin, DeleteView):
    model = Course
    template_name = DELETE_TEMPLATE
    extra_context = {
        "heading": "Delete course",
        "warning": "All topics inside this course will also be deleted. This cannot be undone.",
    }

    def form_valid(self, form):
        title, subject_pk = self.object.title, self.object.subject_id
        delete_course(self.object)
        messages.success(self.request, f'Course "{title}" was deleted.')
        return HttpResponseRedirect(reverse("learning:subject_detail", args=[subject_pk]))


# --------------------------------------------------------------------------- Topics
class TopicCreateView(LoginRequiredMixin, OwnerFormKwargsMixin, SuccessMessageMixin, CreateView):
    model = Topic
    form_class = TopicForm
    template_name = FORM_TEMPLATE
    extra_context = {"heading": "Add topic", "submit_label": "Add topic"}
    success_message = "Topic added."

    @cached_property
    def course(self):
        # Sirf user ka apna course; warna 404. (Login check dispatch mein pehle ho chuka hota hai.)
        return get_object_or_404(Course, pk=self.kwargs["course_pk"], owner=self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["course"] = self.course
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["course"] = self.course
        return context

    def form_valid(self, form):
        form.instance.order = next_topic_order(self.course)  # list ke end mein
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("learning:course_detail", args=[self.course.pk])


class TopicUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, SuccessMessageMixin, UpdateView):
    model = Topic
    form_class = TopicForm
    template_name = FORM_TEMPLATE
    extra_context = {"heading": "Rename topic", "submit_label": "Save changes"}
    success_message = "Topic updated."

    def get_queryset(self):
        return super().get_queryset().select_related("course")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["course"] = self.object.course
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["course"] = self.object.course
        return context

    def get_success_url(self):
        return reverse("learning:course_detail", args=[self.object.course_id])


class TopicDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = Topic
    template_name = DELETE_TEMPLATE
    extra_context = {"heading": "Delete topic", "warning": "This cannot be undone."}
    success_message = "Topic deleted."

    def get_success_url(self):
        return reverse("learning:course_detail", args=[self.object.course_id])


@login_required
@require_POST
def topic_toggle(request, pk):
    topic = get_object_or_404(Topic, pk=pk, owner=request.user)
    toggle_topic_completion(topic)
    return redirect("learning:course_detail", pk=topic.course_id)


@login_required
@require_POST
def topic_move(request, pk):
    topic = get_object_or_404(Topic.objects.select_related("course"), pk=pk, owner=request.user)
    direction = request.POST.get("direction")
    if direction not in {"up", "down"}:
        return HttpResponseBadRequest("Invalid direction.")
    move_topic(topic, direction)
    return redirect("learning:course_detail", pk=topic.course_id)