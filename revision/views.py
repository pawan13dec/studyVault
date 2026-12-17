from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, FormView, ListView, TemplateView, UpdateView

from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin
from learning.models import Subject
from resources.material_views import LearningPrefillMixin
from resources.models import Tag
from resources.services.notes import set_object_tags
from resources.views import redirect_back

from .forms import BulkCardsForm, FlashcardForm
from .models import Flashcard
from .services import stats
from .services.cards import create_cards
from .services.queue import state_q
from .services.scheduler import get_config


class OverviewView(LoginRequiredMixin, TemplateView):
    template_name = "revision/overview.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context.update(
            overview=stats.overview(user),
            forecast=stats.forecast(user),
            activity=stats.recent_activity(user),
            subjects=stats.by_subject(user),
            recall_rate=stats.recall_rate(user),
            mastery_days=get_config().mastery_interval_days,
        )
        return context


# --------------------------------------------------------------------------- Cards
class CardListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = Flashcard
    template_name = "revision/card_list.html"
    context_object_name = "cards"
    paginate_by = 20
    MODES = {"all", "due", "new", "learning", "mastered", "suspended"}

    def get_mode(self) -> str:
        mode = self.request.GET.get("view", "all")
        return mode if mode in self.MODES else "all"

    def get_queryset(self):
        mode = self.get_mode()
        queryset = (
            super()
            .get_queryset()
            .select_related("subject")
            .prefetch_related("tags")
            .filter(state_q(mode, timezone.localdate(), get_config()))
        )
        params = self.request.GET
        q = params.get("q", "").strip()
        if q:
            queryset = queryset.filter(Q(front__icontains=q) | Q(back__icontains=q))
        subject = params.get("subject", "")
        if subject.isdigit():
            queryset = queryset.filter(subject_id=int(subject))
        tag = params.get("tag", "")
        if tag.isdigit():
            queryset = queryset.filter(tags__pk=int(tag))
        return queryset.order_by("due_date", "pk") if mode == "due" else queryset.order_by("-created_at", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        today, config = timezone.localdate(), get_config()
        context.update(
            {
                "mode": self.get_mode(),
                "counts": Flashcard.objects.filter(owner=user).aggregate(
                    total=Count("pk"),
                    due=Count("pk", filter=state_q("due", today, config)),
                    new=Count("pk", filter=state_q("new", today, config)),
                    learning=Count("pk", filter=state_q("learning", today, config)),
                    mastered=Count("pk", filter=state_q("mastered", today, config)),
                    suspended=Count("pk", filter=state_q("suspended", today, config)),
                ),
                "filter_subjects": Subject.objects.filter(owner=user),
                "filter_tags": Tag.objects.filter(owner=user)
                .annotate(card_count=Count("flashcards"))
                .filter(card_count__gt=0),
                "selected_subject": self.request.GET.get("subject", ""),
                "selected_tag": self.request.GET.get("tag", ""),
            }
        )
        return context


class CardDetailView(OwnerQuerysetMixin, DetailView):
    model = Flashcard
    template_name = "revision/card_detail.html"
    context_object_name = "card"

    def get_queryset(self):
        return super().get_queryset().select_related("subject", "course", "topic").prefetch_related("tags")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["history"] = self.object.reviews.all()[:20]
        context["mastery_days"] = get_config().mastery_interval_days
        return context


class CardCreateView(LoginRequiredMixin, LearningPrefillMixin, OwnerFormKwargsMixin, CreateView):
    model = Flashcard
    form_class = FlashcardForm
    template_name = "revision/form.html"
    extra_context = {"heading": "New flashcard", "submit_label": "Save card", "show_add_another": True}

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            set_object_tags(self.object, form.cleaned_data["tags_text"])
        messages.success(self.request, "Card saved.")
        if "add_another" in self.request.POST:
            return redirect("revision:card_create")
        return redirect("revision:card_detail", pk=self.object.pk)


class CardUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, UpdateView):
    model = Flashcard
    form_class = FlashcardForm
    template_name = "revision/form.html"
    extra_context = {"heading": "Edit flashcard", "submit_label": "Save changes"}

    def get_queryset(self):
        return super().get_queryset().prefetch_related("tags")

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()  # schedule fields form mein hain hi nahi: unchanged rehte hain
            set_object_tags(self.object, form.cleaned_data["tags_text"])
        messages.success(self.request, "Card updated.")
        return redirect("revision:card_detail", pk=self.object.pk)


class CardDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = Flashcard
    template_name = "learning/confirm_delete.html"  # Phase 2 ka generic template
    success_url = reverse_lazy("revision:card_list")
    extra_context = {"heading": "Delete flashcard", "warning": "Its review history will also be deleted."}
    success_message = "Card deleted."


class BulkAddView(LoginRequiredMixin, FormView):
    form_class = BulkCardsForm
    template_name = "revision/form.html"
    extra_context = {"heading": "Add many cards", "submit_label": "Add cards"}

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["owner"] = self.request.user
        return kwargs

    def form_valid(self, form):
        created, skipped = create_cards(
            self.request.user,
            form.cleaned_data["lines"],
            subject=form.cleaned_data["subject"],
            tag_names=form.cleaned_data["tags_text"],
        )
        message = f"Added {created} card{'s' if created != 1 else ''}."
        if skipped:
            message += f" Skipped {skipped} that you already had."
        messages.success(self.request, message)
        return redirect("revision:card_list")


@login_required
@require_POST
def card_suspend(request, pk):
    card = get_object_or_404(Flashcard, pk=pk, owner=request.user)
    card.is_suspended = not card.is_suspended
    card.save(update_fields=["is_suspended", "updated_at"])
    messages.success(request, "Card suspended: it won't appear in revision." if card.is_suspended else "Card resumed.")
    return redirect_back(request, "revision:card_detail", card.pk)