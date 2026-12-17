from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("", include("core.urls")),
    path("", include("learning.urls")),
    path("", include("resources.urls")),
    path("", include("assessments.urls")),
    path("", include("interview.urls")),
    path("", include("planner.urls")),
    path("", include("revision.urls")),
    path("", include("guidance.urls")),
    path("", include("analytics.urls")),

]

# Dev mein media serve karna. Private files ke liye Phase 4 mein
# authorized download view banega; yeh sirf profile pictures ke liye hai.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)