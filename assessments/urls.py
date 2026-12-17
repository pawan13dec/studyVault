from django.urls import path

from . import attempt_views, views

app_name = "assessments"

urlpatterns = [
    # Quiz management
    path("quizzes/", views.QuizListView.as_view(), name="quiz_list"),
    path("quizzes/new/", views.QuizCreateView.as_view(), name="quiz_create"),
    path("quizzes/history/", attempt_views.AttemptHistoryView.as_view(), name="attempt_history"),
    path("quizzes/analytics/", attempt_views.QuizAnalyticsView.as_view(), name="quiz_analytics"),
    path("quizzes/<int:pk>/", views.QuizDetailView.as_view(), name="quiz_detail"),
    path("quizzes/<int:pk>/edit/", views.QuizUpdateView.as_view(), name="quiz_update"),
    path("quizzes/<int:pk>/delete/", views.QuizDeleteView.as_view(), name="quiz_delete"),
    path("quizzes/<int:pk>/archive/", views.quiz_archive, name="quiz_archive"),
    path("quizzes/<int:pk>/start/", attempt_views.quiz_start, name="quiz_start"),
    # Questions
    path("quizzes/<int:quiz_pk>/questions/new/", views.QuestionCreateView.as_view(), name="question_create"),
    path("questions/<int:pk>/edit/", views.QuestionUpdateView.as_view(), name="question_update"),
    path("questions/<int:pk>/delete/", views.QuestionDeleteView.as_view(), name="question_delete"),
    # Attempts
    path("attempts/<int:pk>/", attempt_views.attempt_take, name="attempt_take"),
    path("attempts/<int:pk>/save/", attempt_views.attempt_save, name="attempt_save"),
    path("attempts/<int:pk>/submit/", attempt_views.attempt_submit, name="attempt_submit"),
    path("attempts/<int:pk>/result/", attempt_views.attempt_result, name="attempt_result"),
]