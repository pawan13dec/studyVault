from django.urls import path

from . import views

app_name = "learning"

urlpatterns = [
    # Subjects
    path("subjects/", views.SubjectListView.as_view(), name="subject_list"),
    path("subjects/new/", views.SubjectCreateView.as_view(), name="subject_create"),
    path("subjects/<int:pk>/", views.SubjectDetailView.as_view(), name="subject_detail"),
    path("subjects/<int:pk>/edit/", views.SubjectUpdateView.as_view(), name="subject_update"),
    path("subjects/<int:pk>/delete/", views.SubjectDeleteView.as_view(), name="subject_delete"),
    # Courses
    path("courses/", views.CourseListView.as_view(), name="course_list"),
    path("courses/new/", views.CourseCreateView.as_view(), name="course_create"),
    path("courses/<int:pk>/", views.CourseDetailView.as_view(), name="course_detail"),
    path("courses/<int:pk>/edit/", views.CourseUpdateView.as_view(), name="course_update"),
    path("courses/<int:pk>/delete/", views.CourseDeleteView.as_view(), name="course_delete"),
    # Topics
    path("courses/<int:course_pk>/topics/new/", views.TopicCreateView.as_view(), name="topic_create"),
    path("topics/<int:pk>/edit/", views.TopicUpdateView.as_view(), name="topic_update"),
    path("topics/<int:pk>/delete/", views.TopicDeleteView.as_view(), name="topic_delete"),
    path("topics/<int:pk>/toggle/", views.topic_toggle, name="topic_toggle"),
    path("topics/<int:pk>/move/", views.topic_move, name="topic_move"),
]