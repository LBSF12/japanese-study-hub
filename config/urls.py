from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Japanese Study Hub — content admin"
admin.site.site_title = "Japanese Study Hub admin"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("vocab/", include("vocab.urls")),
    path("", include("core.urls")),
    path("", include("study.urls")),
]
