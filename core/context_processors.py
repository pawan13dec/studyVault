from django.urls import reverse

# url_name None = module abhi bana nahi (sidebar mein disabled dikhega).
# match = view-name prefixes jin par yeh item "active" highlight hoga.
NAV_ITEMS = [
    {"label": "Dashboard", "icon": "bi-speedometer2", "url_name": "core:dashboard", "match": ("core:",), "phase": 1},
    {"label": "My Courses", "icon": "bi-journal-bookmark", "url_name": "learning:course_list", "match": ("learning:course_", "learning:topic_"), "phase": 2},
    {"label": "My Subjects", "icon": "bi-collection", "url_name": "learning:subject_list", "match": ("learning:subject_",), "phase": 2},
    {"label": "My Notes", "icon": "bi-journal-text", "url_name": "resources:note_list", "match": ("resources:note_",), "phase": 3},    
    {"label": "Study Materials", "icon": "bi-folder2-open", "url_name": "resources:material_list", "match": ("resources:material_",), "phase": 4},
    {"label": "Diagrams & Mind Maps", "icon": "bi-diagram-3", "url_name": "resources:diagram_list", "match": ("resources:diagram_",), "phase": 5},   
    {"label": "Quiz Center", "icon": "bi-patch-question", "url_name": "assessments:quiz_list", "match": ("assessments:",), "phase": 6}, 
    {"label": "Flashcards & Revision", "icon": "bi-card-text", "url_name": "revision:overview", "match": ("revision:",), "phase": 9},   
    {"label": "Interview Preparation", "icon": "bi-briefcase", "url_name": "interview:question_list", "match": ("interview:",), "phase": 7},    
    {"label": "Study Planner", "icon": "bi-calendar-check", "url_name": "planner:home", "match": ("planner:",), "phase": 8},  
    {"label": "My Progress", "icon": "bi-graph-up-arrow", "url_name": "analytics:overview", "match": ("analytics:",), "phase": 10},    
    {"label": "AI Learning Assistant", "icon": "bi-stars", "url_name": "guidance:home", "match": ("guidance:",), "phase": 10},   
    {"label": "Profile & Settings", "icon": "bi-gear", "url_name": "accounts:profile", "match": ("accounts:",), "phase": 1},
]


def navigation(request):
    """Har template ko sidebar items milte hain (sirf logged-in users ko)."""
    if not request.user.is_authenticated:
        return {}
    current = request.resolver_match.view_name if request.resolver_match else ""
    items = []
    for item in NAV_ITEMS:
        url_name = item["url_name"]
        match = item.get("match", ())
        items.append(
            {
                **item,
                "url": reverse(url_name) if url_name else None,
                "active": bool(url_name) and current.startswith(match),
            }
        )
    return {"nav_items": items}