from django.urls import path

from . import views

app_name = "guidance"

urlpatterns = [
    path("guidance/", views.GuidanceHomeView.as_view(), name="home"),
    path("guidance/refresh/", views.refresh, name="refresh"),
    path("guidance/recommendations/<int:pk>/dismiss/", views.dismiss, name="dismiss"),
    path("guidance/predictions/", views.PredictionsView.as_view(), name="predictions"),
    path("guidance/predictions/train/", views.train, name="train"),
    path("guidance/plan/", views.PlanView.as_view(), name="plan"),
    path("guidance/plan/apply/", views.plan_apply, name="plan_apply"),
]