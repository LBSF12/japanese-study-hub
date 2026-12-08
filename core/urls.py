from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("level/", views.set_level, name="set_level"),
]
