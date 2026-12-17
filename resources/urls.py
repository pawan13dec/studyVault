from django.urls import path

from . import diagram_views, material_views, views

app_name = "resources"

urlpatterns = [
    # Notes
    path("notes/", views.NoteListView.as_view(), name="note_list"),
    path("notes/new/", views.NoteCreateView.as_view(), name="note_create"),
    path("notes/images/upload/", views.note_image_upload, name="note_image_upload"),
    path("notes/images/<uuid:uuid>/", views.note_image, name="note_image"),
    path("notes/<int:pk>/", views.NoteDetailView.as_view(), name="note_detail"),
    path("notes/<int:pk>/edit/", views.NoteUpdateView.as_view(), name="note_update"),
    path("notes/<int:pk>/delete/", views.NoteDeleteView.as_view(), name="note_delete"),
    path("notes/<int:pk>/toggle/<str:action>/", views.note_toggle, name="note_toggle"),
    path("notes/<int:pk>/revision/", views.note_revision, name="note_revision"),
    # Study materials
    path("materials/", material_views.MaterialListView.as_view(), name="material_list"),
    path("materials/upload/", material_views.MaterialUploadView.as_view(), name="material_upload"),
    path("materials/add-link/", material_views.MaterialAddLinkView.as_view(), name="material_add_link"),
    path("materials/<int:pk>/", material_views.MaterialDetailView.as_view(), name="material_detail"),
    path("materials/<int:pk>/edit/", material_views.MaterialUpdateView.as_view(), name="material_update"),
    path("materials/<int:pk>/delete/", material_views.MaterialDeleteView.as_view(), name="material_delete"),
    path("materials/<int:pk>/toggle/<str:action>/", material_views.material_toggle, name="material_toggle"),
    path("materials/<int:pk>/download/", material_views.material_download, name="material_download"),
    path("materials/<int:pk>/preview/", material_views.material_preview, name="material_preview"),
    # Diagrams
    path("diagrams/", diagram_views.DiagramListView.as_view(), name="diagram_list"),
    path("diagrams/new/", diagram_views.DiagramMermaidCreateView.as_view(), name="diagram_create"),
    path("diagrams/upload/", diagram_views.DiagramUploadView.as_view(), name="diagram_upload"),
    path("diagrams/<int:pk>/", diagram_views.DiagramDetailView.as_view(), name="diagram_detail"),
    path("diagrams/<int:pk>/edit/", diagram_views.DiagramUpdateView.as_view(), name="diagram_update"),
    path("diagrams/<int:pk>/delete/", diagram_views.DiagramDeleteView.as_view(), name="diagram_delete"),
    path("diagrams/<int:pk>/toggle/<str:action>/", diagram_views.diagram_toggle, name="diagram_toggle"),
    path("diagrams/<int:pk>/image/", diagram_views.diagram_image, name="diagram_image"),
    path("diagrams/<int:pk>/download/", diagram_views.diagram_download, name="diagram_download"),
]