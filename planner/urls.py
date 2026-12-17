from django.urls import path

from . import goal_views, roadmap_views, views

app_name = "planner"

urlpatterns = [
    path("planner/", views.PlannerHomeView.as_view(), name="home"),
    path("planner/calendar/", views.CalendarView.as_view(), name="calendar"),
    # Tasks
    path("planner/tasks/", views.TaskListView.as_view(), name="task_list"),
    path("planner/tasks/new/", views.TaskCreateView.as_view(), name="task_create"),
    path("planner/tasks/quick-add/", views.task_quick_add, name="task_quick_add"),
    path("planner/tasks/<int:pk>/edit/", views.TaskUpdateView.as_view(), name="task_update"),
    path("planner/tasks/<int:pk>/delete/", views.TaskDeleteView.as_view(), name="task_delete"),
    path("planner/tasks/<int:pk>/complete/", views.task_complete, name="task_complete"),
    path("planner/tasks/<int:pk>/status/", views.task_status, name="task_status"),
    path("planner/tasks/<int:pk>/dismiss-reminder/", views.task_dismiss_reminder, name="task_dismiss_reminder"),
    # Goals
    path("planner/goals/", goal_views.GoalListView.as_view(), name="goal_list"),
    path("planner/goals/new/", goal_views.GoalCreateView.as_view(), name="goal_create"),
    path("planner/goals/<int:pk>/", goal_views.GoalDetailView.as_view(), name="goal_detail"),
    path("planner/goals/<int:pk>/edit/", goal_views.GoalUpdateView.as_view(), name="goal_update"),
    path("planner/goals/<int:pk>/delete/", goal_views.GoalDeleteView.as_view(), name="goal_delete"),
    # Roadmaps
    path("planner/roadmaps/", roadmap_views.RoadmapListView.as_view(), name="roadmap_list"),
    path("planner/roadmaps/new/", roadmap_views.RoadmapCreateView.as_view(), name="roadmap_create"),
    path("planner/roadmaps/<int:pk>/", roadmap_views.RoadmapDetailView.as_view(), name="roadmap_detail"),
    path("planner/roadmaps/<int:pk>/edit/", roadmap_views.RoadmapUpdateView.as_view(), name="roadmap_update"),
    path("planner/roadmaps/<int:pk>/delete/", roadmap_views.RoadmapDeleteView.as_view(), name="roadmap_delete"),
    path("planner/roadmaps/<int:pk>/steps/add/", roadmap_views.step_add, name="step_add"),
    path("planner/steps/<int:pk>/edit/", roadmap_views.StepUpdateView.as_view(), name="step_update"),
    path("planner/steps/<int:pk>/delete/", roadmap_views.StepDeleteView.as_view(), name="step_delete"),
    path("planner/steps/<int:pk>/toggle/", roadmap_views.step_toggle, name="step_toggle"),
    path("planner/steps/<int:pk>/move/", roadmap_views.step_move, name="step_move"),
    path("planner/steps/<int:pk>/to-task/", roadmap_views.step_to_task, name="step_to_task"),
]