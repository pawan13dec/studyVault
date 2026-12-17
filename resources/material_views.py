from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST, require_safe
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin
from learning.models import Course, Subject, Topic

from .material_forms import MaterialEditForm, MaterialFileForm, MaterialLinkForm
from .models import StudyMaterial, Tag
from .services.materials import read_text_preview
from .services.notes import set_object_tags
from .views import redirect_back

Kind = StudyMaterial.Kind
MATERIAL_TOGGLES = {"bookmark": "is_bookmarked", "archive": "is_archived"}


# --------------------------------------------------------------------------- List
class MaterialListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = StudyMaterial
    template_name = "resources/material_list.html"
    context_object_name = "materials"
    paginate_by = 12
    MODES = {"all", "bookmarked", "archived"}

    def get_mode(self) -> str:
        mode = self.request.GET.get("view", "all")
        return mode if mode in self.MODES else "all"

    def get_queryset(self):
        queryset = super().get_queryset().select_related("subject", "course").prefetch_related("tags")
        mode = self.get_mode()
        if mode == "archived":
            queryset = queryset.filter(is_archived=True)
        else:
            queryset = queryset.filter(is_archived=False)
            if mode == "bookmarked":
                queryset = queryset.filter(is_bookmarked=True)

        params = self.request.GET
        q = params.get("q", "").strip()
        if q:
            queryset = queryset.filter(
                Q(title__icontains=q)
                | Q(description__icontains=q)
                | Q(author__icontains=q)
                | Q(original_name__icontains=q)
            )
        kind = params.get("kind", "")
        if kind in Kind.values:
            queryset = queryset.filter(kind=kind)
        subject = params.get("subject", "")
        if subject.isdigit():
            queryset = queryset.filter(subject_id=int(subject))
        tag = params.get("tag", "")
        if tag.isdigit():
            queryset = queryset.filter(tags__pk=int(tag))
        return queryset.order_by("-created_at", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        params = self.request.GET
        context.update(
            {
                "mode": self.get_mode(),
                "counts": StudyMaterial.objects.filter(owner=user).aggregate(
                    total=Count("pk", filter=Q(is_archived=False)),
                    bookmarked=Count("pk", filter=Q(is_archived=False, is_bookmarked=True)),
                    archived=Count("pk", filter=Q(is_archived=True)),
                ),
                "filter_subjects": Subject.objects.filter(owner=user),
                "filter_tags": Tag.objects.filter(owner=user)
                .annotate(material_count=Count("materials", filter=Q(materials__is_archived=False)))
                .filter(material_count__gt=0),
                "kind_choices": Kind.choices,
                "selected_kind": params.get("kind", ""),
                "selected_subject": params.get("subject", ""),
                "selected_tag": params.get("tag", ""),
            }
        )
        return context


# --------------------------------------------------------------------------- Detail
class MaterialDetailView(OwnerQuerysetMixin, DetailView):
    model = StudyMaterial
    template_name = "resources/material_detail.html"
    context_object_name = "material"

    def get_queryset(self):
        return (
            super().get_queryset().select_related("subject", "course", "topic").prefetch_related("tags")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        material = context["material"]
        context["preview_kind"] = material.preview_kind
        if material.preview_kind == "text":
            try:
                context["text_preview"], context["text_truncated"] = read_text_preview(material)
            except FileNotFoundError:
                context["file_missing"] = True
        return context


# --------------------------------------------------------------------------- Create / Update / Delete
class LearningPrefillMixin:
    """?subject= / ?course= / ?topic= se form pehle se bhar do (sirf user ke apne objects)."""

    def get_initial(self):
        initial = super().get_initial()
        for key, model in (("subject", Subject), ("course", Course), ("topic", Topic)):
            value = self.request.GET.get(key, "")
            if value.isdigit() and model.objects.filter(owner=self.request.user, pk=int(value)).exists():
                initial[key] = int(value)
        return initial


class MaterialCreateBase(LoginRequiredMixin, LearningPrefillMixin, OwnerFormKwargsMixin, CreateView):
    model = StudyMaterial
    template_name = "resources/material_form.html"
    success_message = "Material added."

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            set_object_tags(self.object, form.cleaned_data["tags_text"])
        messages.success(self.request, self.success_message)
        return redirect("resources:material_detail", pk=self.object.pk)


class MaterialUploadView(MaterialCreateBase):
    form_class = MaterialFileForm
    extra_context = {"heading": "Upload a file", "submit_label": "Upload"}
    success_message = "File uploaded."


class MaterialAddLinkView(MaterialCreateBase):
    form_class = MaterialLinkForm
    extra_context = {"heading": "Add a link", "submit_label": "Save link"}
    success_message = "Link saved."


class MaterialUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, UpdateView):
    model = StudyMaterial
    form_class = MaterialEditForm
    template_name = "resources/material_form.html"
    extra_context = {"heading": "Edit material", "submit_label": "Save changes"}

    def get_queryset(self):
        return super().get_queryset().prefetch_related("tags")

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            set_object_tags(self.object, form.cleaned_data["tags_text"])
        messages.success(self.request, "Material updated.")
        return redirect("resources:material_detail", pk=self.object.pk)


class MaterialDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = StudyMaterial
    template_name = "learning/confirm_delete.html"  # Phase 2 ka generic template
    success_url = reverse_lazy("resources:material_list")
    extra_context = {
        "heading": "Delete material",
        "warning": "The stored file (if any) will be permanently deleted. This cannot be undone.",
    }
    success_message = "Material deleted."  # file disk se signal ke zariye hat jati hai


# --------------------------------------------------------------------------- Quick actions
@login_required
@require_POST
def material_toggle(request, pk, action):
    if action not in MATERIAL_TOGGLES:
        raise Http404("Unknown action.")
    material = get_object_or_404(StudyMaterial, pk=pk, owner=request.user)
    field = MATERIAL_TOGGLES[action]
    setattr(material, field, not getattr(material, field))
    material.save(update_fields=[field])
    return redirect_back(request, "resources:material_detail", material.pk)


# --------------------------------------------------------------------------- Authorized file access
def _open_file(material):
    if not material.is_file or not material.file:
        raise Http404("This material has no file.")
    try:
        return material.file.open("rb")
    except FileNotFoundError:
        raise Http404("The file is missing from storage.")


@login_required
@require_safe
def material_download(request, pk):
    """Hamesha attachment: browser file save karta hai, kholta nahi."""
    material = get_object_or_404(StudyMaterial, pk=pk, owner=request.user, kind=Kind.FILE)
    return FileResponse(
        _open_file(material),
        as_attachment=True,
        filename=material.original_name or f"material-{material.pk}{material.file_ext}",
        content_type=material.content_type or "application/octet-stream",
    )


@login_required
@require_safe
@xframe_options_sameorigin  # project ka global X_FRAME_OPTIONS=DENY hai; PDF iframe ke liye sirf yahan sameorigin
def material_preview(request, pk):
    """Inline dikhana sirf PDF aur images ke liye."""
    material = get_object_or_404(StudyMaterial, pk=pk, owner=request.user, kind=Kind.FILE)
    if material.preview_kind not in {"pdf", "image"}:
        raise Http404("No preview for this file type.")
    response = FileResponse(_open_file(material), content_type=material.content_type)
    response["Cache-Control"] = "private, max-age=600"
    return response