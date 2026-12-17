from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe
from django.views.generic import ListView

from learning.mixins import ListFilterContextMixin, OwnerQuerysetMixin
from learning.models import Subject

from .models import Flashcard, ReviewRecord
from .services.queue import next_card, queue_counts
from .services.review import preview_intervals, review_card
from .services.scheduler import get_config


def subject_param(request, data):
    """Sirf user ka apna subject (warna None)."""
    value = data.get("subject", "")
    if value.isdigit() and Subject.objects.filter(owner=request.user, pk=int(value)).exists():
        return int(value)
    return None


def study_url(subject_id=None) -> str:
    base = reverse("revision:study")
    return f"{base}?{urlencode({'subject': subject_id})}" if subject_id else base


@login_required
@require_safe
def study(request):
    user, config, today = request.user, get_config(), timezone.localdate()
    subject_id = subject_param(request, request.GET)

    card_id = request.GET.get("card", "")
    if card_id.isdigit():  # kisi ek card ko seedha practice karna (due na ho to bhi)
        card = Flashcard.objects.filter(owner=user, pk=int(card_id)).select_related("subject").first()
    else:
        card = next_card(user, today=today, config=config, subject_id=subject_id)

    context = {
        "card": card,
        "subject_id": subject_id,
        "filter_subjects": Subject.objects.filter(owner=user),
        "counts": queue_counts(user, today=today, config=config, subject_id=subject_id),
        "has_cards": Flashcard.objects.filter(owner=user).exists(),
    }
    if card is not None:
        context["previews"] = preview_intervals(card, today, config)
    else:
        context["next_due"] = (
            Flashcard.objects.filter(owner=user, is_suspended=False, review_count__gt=0, due_date__gt=today)
            .order_by("due_date")
            .values_list("due_date", flat=True)
            .first()
        )
    return render(request, "revision/study.html", context)


@login_required
@require_POST
def rate(request, pk):
    card = get_object_or_404(Flashcard, pk=pk, owner=request.user)
    rating = request.POST.get("rating")
    if rating not in ReviewRecord.Rating.values:
        return HttpResponseBadRequest("Invalid rating.")
    expected = request.POST.get("review_count", "")
    record = review_card(card, rating, expected_review_count=int(expected) if expected.isdigit() else None)
    if record is None:
        messages.info(request, "This card was already reviewed (maybe in another tab), so that rating was skipped.")
    return redirect(study_url(subject_param(request, request.POST)))


class HistoryView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = ReviewRecord
    template_name = "revision/history.html"
    context_object_name = "records"
    paginate_by = 25

    def get_queryset(self):
        queryset = super().get_queryset().select_related("card")
        params = self.request.GET
        q = params.get("q", "").strip()
        if q:
            queryset = queryset.filter(card__front__icontains=q)
        rating = params.get("rating", "")
        if rating in ReviewRecord.Rating.values:
            queryset = queryset.filter(rating=rating)
        return queryset.order_by("-reviewed_at", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["rating_choices"] = ReviewRecord.Rating.choices
        context["selected_rating"] = self.request.GET.get("rating", "")
        return context