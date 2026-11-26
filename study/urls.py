from django.urls import path

from . import views

app_name = "study"

urlpatterns = [
    path("", views.today, name="today"),
    path("start/", views.start_today, name="start_today"),
    path("session/<int:pk>/", views.session_view, name="session"),
    path("drill/", views.drill_start, name="drill"),
    path("grammar/", views.grammar_list, name="grammar"),
    path("grammar/<int:pk>/", views.grammar_detail, name="grammar_detail"),
    path("grammar/<int:pk>/practise/", views.grammar_practice, name="grammar_practice"),
    path("words/practise/", views.words_practice, name="words_practice"),
    path("reading/", views.reading_list, name="reading"),
    path("reading/<int:pk>/practise/", views.reading_practice, name="reading_practice"),
    path("mistakes/", views.mistakes, name="mistakes"),
    path("mistakes/practise/", views.mistakes_practice, name="mistakes_practice"),
    path("settings/", views.settings_view, name="settings"),
    path("resources/", views.resources, name="resources"),
    path("export/", views.export_page, name="export"),
    path("export/<slug:kind>.tsv", views.export_download, name="export_download"),
]
