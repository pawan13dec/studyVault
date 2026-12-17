from django.urls import path

from . import export_views, session_views, views

app_name = "analytics"

urlpatterns = [
    path("progress/", views.OverviewView.as_view(), name="overview"),
    # Study sessions
    path("progress/sessions/", session_views.SessionListView.as_view(), name="session_list"),
    path("progress/sessions/new/", session_views.SessionCreateView.as_view(), name="session_create"),
    path("progress/sessions/<int:pk>/edit/", session_views.SessionUpdateView.as_view(), name="session_update"),
    path("progress/sessions/<int:pk>/delete/", session_views.SessionDeleteView.as_view(), name="session_delete"),
    path("progress/timer/start/", session_views.timer_start, name="timer_start"),
    path("progress/timer/stop/", session_views.timer_stop, name="timer_stop"),
    # Exports
    path("progress/export/all.xlsx", export_views.export_xlsx, name="export_xlsx"),
    path("progress/export/<slug:report>.csv", export_views.export_csv, name="export_csv"),
]