from django.urls import path

from . import views

app_name = "talk"

urlpatterns = [
    path("", views.home, name="home"),
    path("start/", views.start, name="start"),
    path("<int:pk>/", views.room, name="room"),
    path("<int:pk>/say/", views.say, name="say"),
    path("<int:pk>/end/", views.end, name="end"),
    path("<int:pk>/live/", views.live, name="live"),
    path("<int:pk>/record/", views.record, name="record"),
    path("<int:pk>/hint/", views.hint, name="hint"),
    path("turn/<int:turn_pk>/translate/", views.translate, name="translate"),
    path("<int:pk>/feedback/", views.feedback, name="feedback"),
    path("<int:pk>/delete/", views.delete, name="delete"),
]
