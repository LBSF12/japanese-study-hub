from django.urls import path

from . import views

app_name = "ai"

urlpatterns = [
    path("chat/", views.chat, name="chat"),
    path("settings/", views.settings_page, name="settings"),
    path("explain/exercise/<int:pk>/", views.explain_exercise, name="explain_exercise"),
]
