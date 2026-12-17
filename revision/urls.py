from django.urls import path

from . import study_views, views

app_name = "revision"

urlpatterns = [
    path("revision/", views.OverviewView.as_view(), name="overview"),
    path("revision/study/", study_views.study, name="study"),
    path("revision/history/", study_views.HistoryView.as_view(), name="history"),
    path("revision/cards/", views.CardListView.as_view(), name="card_list"),
    path("revision/cards/new/", views.CardCreateView.as_view(), name="card_create"),
    path("revision/cards/bulk/", views.BulkAddView.as_view(), name="card_bulk"),
    path("revision/cards/<int:pk>/", views.CardDetailView.as_view(), name="card_detail"),
    path("revision/cards/<int:pk>/edit/", views.CardUpdateView.as_view(), name="card_update"),
    path("revision/cards/<int:pk>/delete/", views.CardDeleteView.as_view(), name="card_delete"),
    path("revision/cards/<int:pk>/suspend/", views.card_suspend, name="card_suspend"),
    path("revision/cards/<int:pk>/rate/", study_views.rate, name="rate"),
]