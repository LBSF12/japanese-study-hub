from django.urls import path

from . import site_password, views

app_name = "core"

urlpatterns = [
    path("level/", views.set_level, name="set_level"),
    path("login/", site_password.login, name="login"),
    path("logout/", site_password.logout, name="logout"),
    path("healthz", site_password.healthz, name="healthz"),
]
