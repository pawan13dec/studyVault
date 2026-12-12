from django.urls import path

from . import views

app_name = "resources"

urlpatterns = [
    path("notes/", views.NoteListView.as_view(), name="note_list"),
    path("notes/new/", views.NoteCreateView.as_view(), name="note_create"),
    path("notes/images/upload/", views.note_image_upload, name="note_image_upload"),
    path("notes/images/<uuid:uuid>/", views.note_image, name="note_image"),
    path("notes/<int:pk>/", views.NoteDetailView.as_view(), name="note_detail"),
    path("notes/<int:pk>/edit/", views.NoteUpdateView.as_view(), name="note_update"),
    path("notes/<int:pk>/delete/", views.NoteDeleteView.as_view(), name="note_delete"),
    path("notes/<int:pk>/toggle/<str:action>/", views.note_toggle, name="note_toggle"),
    path("notes/<int:pk>/revision/", views.note_revision, name="note_revision"),
]