from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST, require_safe
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin
from learning.models import Subject

from .diagram_forms import DiagramEditForm, DiagramImageForm, DiagramMermaidForm
from .material_views import LearningPrefillMixin
from .models import Diagram, Note, Tag
from .services.diagrams import export_filename
from .services.notes import set_object_tags
from .views import redirect_back

DIAGRAM_TOGGLES = {"bookmark": "is_bookmarked", "archive": "is_archived"}
FORM_TEMPLATE = "resources/diagram_form.html"


# --------------------------------------------------------------------------- List
class DiagramListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = Diagram
    template_name = "resources/diagram_list.html"
    context_object_name = "diagrams"
    paginate_by = 12
    MODES = {"all", "bookmarked", "archived"}

    def get_mode(self) -> str:
        mode = self.request.GET.get("view", "all")
        return mode if mode in self.MODES else "all"

    def get_queryset(self):
        queryset = super().get_queryset().defer("mermaid_code").select_related("subject").prefetch_related("tags")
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
                Q(title__icontains=q) | Q(description__icontains=q) | Q(mermaid_code__icontains=q)
            )
        kind = params.get("kind", "")
        if kind in Diagram.Kind.values:
            queryset = queryset.filter(kind=kind)
        source = params.get("source", "")
        if source in Diagram.Source.values:
            queryset = queryset.filter(source=source)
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
                "counts": Diagram.objects.filter(owner=user).aggregate(
                    total=Count("pk", filter=Q(is_archived=False)),
                    bookmarked=Count("pk", filter=Q(is_archived=False, is_bookmarked=True)),
                    archived=Count("pk", filter=Q(is_archived=True)),
                ),
                "filter_subjects": Subject.objects.filter(owner=user),
                "filter_tags": Tag.objects.filter(owner=user)
                .annotate(diagram_count=Count("diagrams", filter=Q(diagrams__is_archived=False)))
                .filter(diagram_count__gt=0),
                "kind_choices": Diagram.Kind.choices,
                "source_choices": Diagram.Source.choices,
                "selected_kind": params.get("kind", ""),
                "selected_source": params.get("source", ""),
                "selected_subject": params.get("subject", ""),
                "selected_tag": params.get("tag", ""),
            }
        )
        return context


# --------------------------------------------------------------------------- Detail
class DiagramDetailView(OwnerQuerysetMixin, DetailView):
    model = Diagram
    template_name = "resources/diagram_detail.html"
    context_object_name = "diagram"

    def get_queryset(self):
        return (
            super().get_queryset().select_related("subject", "course", "topic").prefetch_related("tags")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Extra safety: sirf user ke apne notes dikhao.
        context["linked_notes"] = context["diagram"].notes.filter(owner=self.request.user).defer("content")
        return context


# --------------------------------------------------------------------------- Create / Update / Delete
class DiagramCreateBase(LoginRequiredMixin, LearningPrefillMixin, OwnerFormKwargsMixin, CreateView):
    model = Diagram
    template_name = FORM_TEMPLATE
    default_kind = Diagram.Kind.OTHER
    success_message = "Diagram saved."

    def get_initial(self):
        initial = super().get_initial()
        kind = self.request.GET.get("kind", "")
        initial["kind"] = kind if kind in Diagram.Kind.values else self.default_kind
        note_id = self.request.GET.get("note", "")
        if note_id.isdigit() and Note.objects.filter(owner=self.request.user, pk=int(note_id)).exists():
            initial["notes"] = [int(note_id)]
        return initial

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()  # linked notes (ManyToMany) form.save() khud save karta hai
            set_object_tags(self.object, form.cleaned_data["tags_text"])
        messages.success(self.request, self.success_message)
        return redirect("resources:diagram_detail", pk=self.object.pk)


class DiagramMermaidCreateView(DiagramCreateBase):
    form_class = DiagramMermaidForm
    default_kind = Diagram.Kind.FLOWCHART
    extra_context = {"heading": "New Mermaid diagram", "submit_label": "Save diagram", "use_mermaid_editor": True}


class DiagramUploadView(DiagramCreateBase):
    form_class = DiagramImageForm
    extra_context = {"heading": "Upload a diagram image", "submit_label": "Upload", "use_mermaid_editor": False}


class DiagramUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, UpdateView):
    model = Diagram
    form_class = DiagramEditForm
    template_name = FORM_TEMPLATE
    extra_context = {"heading": "Edit diagram", "submit_label": "Save changes"}

    def get_queryset(self):
        return super().get_queryset().prefetch_related("tags")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["use_mermaid_editor"] = self.object.is_mermaid
        return context

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            set_object_tags(self.object, form.cleaned_data["tags_text"])
        messages.success(self.request, "Diagram updated.")
        return redirect("resources:diagram_detail", pk=self.object.pk)


class DiagramDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = Diagram
    template_name = "learning/confirm_delete.html"  # Phase 2 ka generic template
    success_url = reverse_lazy("resources:diagram_list")
    extra_context = {
        "heading": "Delete diagram",
        "warning": "The diagram (and its stored image, if any) will be permanently deleted. This cannot be undone.",
    }
    success_message = "Diagram deleted."  # image disk se signal ke zariye hat jati hai


# --------------------------------------------------------------------------- Quick actions
@login_required
@require_POST
def diagram_toggle(request, pk, action):
    if action not in DIAGRAM_TOGGLES:
        raise Http404("Unknown action.")
    diagram = get_object_or_404(Diagram.objects.defer("mermaid_code"), pk=pk, owner=request.user)
    field = DIAGRAM_TOGGLES[action]
    setattr(diagram, field, not getattr(diagram, field))
    diagram.save(update_fields=[field])
    return redirect_back(request, "resources:diagram_detail", diagram.pk)


# --------------------------------------------------------------------------- Authorized file access
def _open_image(diagram):
    if not diagram.is_image or not diagram.file:
        raise Http404("This diagram has no image.")
    try:
        return diagram.file.open("rb")
    except FileNotFoundError:
        raise Http404("The image is missing from storage.")


@login_required
@require_safe
def diagram_image(request, pk):
    """Inline image (detail page aur list thumbnails ke liye). Sirf owner ko."""
    diagram = get_object_or_404(Diagram, pk=pk, owner=request.user, source=Diagram.Source.IMAGE)
    response = FileResponse(_open_image(diagram), content_type=diagram.content_type or "application/octet-stream")
    response["Cache-Control"] = "private, max-age=600"
    return response


@login_required
@require_safe
def diagram_download(request, pk):
    """Image diagram: original file. Mermaid diagram: .mmd text file. Hamesha attachment."""
    diagram = get_object_or_404(Diagram, pk=pk, owner=request.user)
    if diagram.is_image:
        return FileResponse(
            _open_image(diagram),
            as_attachment=True,
            filename=diagram.original_name or f"diagram-{diagram.pk}{diagram.file_ext}",
            content_type=diagram.content_type or "application/octet-stream",
        )
    response = HttpResponse(diagram.mermaid_code, content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{export_filename(diagram)}"'
    return response