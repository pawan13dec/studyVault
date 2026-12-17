from django.urls import path

from . import practice_views, views

app_name = "interview"

urlpatterns = [
    path("interview/", views.QuestionListView.as_view(), name="question_list"),
    path("interview/new/", views.QuestionCreateView.as_view(), name="question_create"),
    path("interview/import-starter/", views.import_starter, name="import_starter"),
    path("interview/practice/", practice_views.practice, name="practice"),
    path("interview/practice/<int:pk>/rate/", practice_views.practice_rate, name="practice_rate"),
    path("interview/history/", practice_views.PracticeHistoryView.as_view(), name="history"),
    path("interview/readiness/", practice_views.ReadinessView.as_view(), name="readiness"),
    path("interview/<int:pk>/", views.QuestionDetailView.as_view(), name="question_detail"),
    path("interview/<int:pk>/edit/", views.QuestionUpdateView.as_view(), name="question_update"),
    path("interview/<int:pk>/delete/", views.QuestionDeleteView.as_view(), name="question_delete"),
    path("interview/<int:pk>/status/", views.question_status, name="question_status"),
    path("interview/<int:pk>/save/", views.question_save_toggle, name="question_save"),
    path("interview/<int:pk>/answer/", views.question_answer, name="question_answer"),
]