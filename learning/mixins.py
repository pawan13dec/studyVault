from django.contrib.auth.mixins import LoginRequiredMixin


class OwnerQuerysetMixin(LoginRequiredMixin):
    """Queryset sirf logged-in user ke apne objects tak limit karta hai.

    Dusre user ki pk URL mein daalo to object queryset mein hi nahi milta,
    isliye Django 404 deta hai. Yahi hamara asli authorization layer hai.
    """

    def get_queryset(self):
        return super().get_queryset().filter(owner=self.request.user)


class OwnerFormKwargsMixin:
    """Form ko `owner` pass karta hai (forms.py mein ownership check ke liye)."""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["owner"] = self.request.user
        return kwargs


class ListFilterContextMixin:
    """Search text aur pagination links ke liye query string context mein daalta hai."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        context["query_string"] = params.urlencode()
        context["q"] = self.request.GET.get("q", "").strip()
        return context