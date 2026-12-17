from pathlib import Path
from .models import Diagram, Note, NoteImage, Tag
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST, require_safe
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

# Generic ownership mixins learning app mein hain. (Phase 11 mein core mein shift karenge.)
from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin
from learning.models import Course, Subject, Topic

from .forms import NoteForm, NoteImageUploadForm
from .models import Note, NoteImage, Tag
from .services.notes import TOGGLE_FIELDS, set_note_tags, toggle_note_flag

IMAGE_CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def redirect_back(request, fallback_name, *fallback_args):
    """POST ke baad wapas usi page par bhejo (sirf apni site ke URL par: open redirect se bachav)."""
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(next_url)
    return redirect(fallback_name, *fallback_args)


# --------------------------------------------------------------------------- List
class NoteListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = Note
    template_name = "resources/note_list.html"
    context_object_name = "notes"
    paginate_by = 10
    MODES = {"all", "important", "bookmarked", "archived"}

    def get_mode(self) -> str:
        mode = self.request.GET.get("view", "all")
        return mode if mode in self.MODES else "all"

    def get_queryset(self):
        # defer("content"): list page par bada HTML load karne ki zaroorat nahi.
        queryset = (
            super()
            .get_queryset()
            .defer("content")
            .select_related("subject", "course", "topic")
            .prefetch_related("tags")
        )
        mode = self.get_mode()
        if mode == "archived":
            queryset = queryset.filter(is_archived=True)
        else:
            queryset = queryset.filter(is_archived=False)
            if mode == "important":
                queryset = queryset.filter(is_important=True)
            elif mode == "bookmarked":
                queryset = queryset.filter(is_bookmarked=True)

        params = self.request.GET
        q = params.get("q", "").strip()
        if q:
            queryset = queryset.filter(Q(title__icontains=q) | Q(plain_text__icontains=q))
        subject = params.get("subject", "")
        if subject.isdigit():
            queryset = queryset.filter(subject_id=int(subject))
        tag = params.get("tag", "")
        if tag.isdigit():
            queryset = queryset.filter(tags__pk=int(tag))
        category = params.get("category", "")
        if category in Note.Category.values:
            queryset = queryset.filter(category=category)
        status = params.get("status", "")
        if status in Note.RevisionStatus.values:
            queryset = queryset.filter(revision_status=status)
        return queryset.order_by("-updated_at", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        params = self.request.GET
        context.update(
            {
                "mode": self.get_mode(),
                "counts": Note.objects.filter(owner=user).aggregate(
                    total=Count("pk", filter=Q(is_archived=False)),
                    important=Count("pk", filter=Q(is_archived=False, is_important=True)),
                    bookmarked=Count("pk", filter=Q(is_archived=False, is_bookmarked=True)),
                    archived=Count("pk", filter=Q(is_archived=True)),
                ),
                "filter_subjects": Subject.objects.filter(owner=user),
                # Sirf woh tags jo kisi active note par lage hain.
                "filter_tags": Tag.objects.filter(owner=user)
                .annotate(note_count=Count("notes", filter=Q(notes__is_archived=False)))
                .filter(note_count__gt=0),
                "category_choices": Note.Category.choices,
                "status_choices": Note.RevisionStatus.choices,
                "selected_subject": params.get("subject", ""),
                "selected_tag": params.get("tag", ""),
                "selected_category": params.get("category", ""),
                "selected_status": params.get("status", ""),
            }
        )
        return context


# --------------------------------------------------------------------------- Detail
class NoteDetailView(OwnerQuerysetMixin, DetailView):
    model = Note
    template_name = "resources/note_detail.html"
    context_object_name = "note"

    def get_queryset(self):
        return (
            super().get_queryset().select_related("subject", "course", "topic").prefetch_related("tags")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["revision_choices"] = Note.RevisionStatus.choices
        context["linked_diagrams"] = Diagram.objects.filter(
            owner=self.request.user, notes=self.object, is_archived=False
        )
        return context


# --------------------------------------------------------------------------- Create / Update / Delete
class NoteCreateView(LoginRequiredMixin, OwnerFormKwargsMixin, CreateView):
    model = Note
    form_class = NoteForm
    template_name = "resources/note_form.html"
    extra_context = {"heading": "New note", "submit_label": "Create note"}

    def get_initial(self):
        """?subject= / ?course= / ?topic= se form pehle se bhar do (sirf user ke apne objects)."""
        initial = super().get_initial()
        for key, model in (("subject", Subject), ("course", Course), ("topic", Topic)):
            value = self.request.GET.get(key, "")
            if value.isdigit() and model.objects.filter(owner=self.request.user, pk=int(value)).exists():
                initial[key] = int(value)
        return initial

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            set_note_tags(self.object, form.cleaned_data["tags_text"])
        messages.success(self.request, "Note created.")
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse("resources:note_detail", args=[self.object.pk])


class NoteUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, UpdateView):
    model = Note
    form_class = NoteForm
    template_name = "resources/note_form.html"
    extra_context = {"heading": "Edit note", "submit_label": "Save changes"}

    def get_queryset(self):
        return super().get_queryset().prefetch_related("tags")

    def form_valid(self, form):
        with transaction.atomic():
            # Row lock + version check: do tabs ek saath save karein to ek hi jeet-ta hai.
            current = Note.objects.select_for_update().get(pk=self.object.pk, owner=self.request.user)
            if form.cleaned_data.get("loaded_version") != current.version:
                form.add_error(
                    None,
                    "This note was changed in another tab or device after you opened it. "
                    "Copy your text, reload this page, and apply your changes again.",
                )
                return self.form_invalid(form)
            note = form.save(commit=False)
            note.version = current.version + 1
            note.save()
            set_note_tags(note, form.cleaned_data["tags_text"])
        self.object = note
        messages.success(self.request, "Note updated.")
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse("resources:note_detail", args=[self.object.pk])


class NoteDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = Note
    template_name = "learning/confirm_delete.html"  # Phase 2 ka generic template
    success_url = reverse_lazy("resources:note_list")
    extra_context = {"heading": "Delete note", "warning": "This cannot be undone."}
    success_message = "Note deleted."


# --------------------------------------------------------------------------- Quick actions (POST only)
@login_required
@require_POST
def note_toggle(request, pk, action):
    if action not in TOGGLE_FIELDS:
        raise Http404("Unknown action.")
    note = get_object_or_404(Note.objects.defer("content"), pk=pk, owner=request.user)
    toggle_note_flag(note, action)
    return redirect_back(request, "resources:note_detail", note.pk)


@login_required
@require_POST
def note_revision(request, pk):
    note = get_object_or_404(Note.objects.defer("content"), pk=pk, owner=request.user)
    status = request.POST.get("status")
    if status not in Note.RevisionStatus.values:
        return HttpResponseBadRequest("Invalid revision status.")
    note.revision_status = status
    note.save(update_fields=["revision_status"])
    messages.success(request, "Revision status updated.")
    return redirect_back(request, "resources:note_detail", note.pk)


# --------------------------------------------------------------------------- Images
@login_required
@require_POST
def note_image_upload(request):
    """CKEditor yahan image POST karta hai. Response format: {"url": "..."} ya {"error": {"message": "..."}}."""
    form = NoteImageUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        message = form.errors.get("upload", ["Invalid upload."])[0]
        return JsonResponse({"error": {"message": message}}, status=400)
    image = NoteImage.objects.create(owner=request.user, image=form.cleaned_data["upload"])
    return JsonResponse({"url": reverse("resources:note_image", args=[image.uuid])})


@login_required
@require_safe
def note_image(request, uuid):
    """Authorized image download: sirf owner ko milti hai, baaki sab ko 404."""
    image = get_object_or_404(NoteImage, uuid=uuid, owner=request.user)
    try:
        file_handle = image.image.open("rb")
    except FileNotFoundError:
        raise Http404("Image file missing.")
    content_type = IMAGE_CONTENT_TYPES.get(Path(image.image.name).suffix.lower(), "application/octet-stream")
    response = FileResponse(file_handle, content_type=content_type)
    response["Cache-Control"] = "private, max-age=3600"
    return response