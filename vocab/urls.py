from django.urls import path

from . import views

app_name = "vocab"

urlpatterns = [
    path("", views.vocab_list, name="list"),
    path("saved/", views.vocab_list, {"saved_only": True}, name="saved"),
    path("<int:pk>/", views.vocab_detail, name="detail"),
    path("<int:pk>/peek/", views.vocab_peek, name="peek"),
    path("<int:pk>/mark/", views.mark_word, name="mark"),
    path("phone.html", views.phone_page, name="phone_page"),
    path("marks/reset/", views.reset_marks, name="reset_marks"),
    path("<int:pk>/save/", views.toggle_saved, name="toggle_saved"),
    path("import/", views.import_upload, name="import_upload"),
    path("import/<int:pk>/mapping/", views.import_mapping, name="import_mapping"),
    path("import/<int:pk>/preview/", views.import_preview, name="import_preview"),
    path("export/", views.export_view, name="export"),
    path("lookup/", views.lookup, name="lookup"),
    path("quick-add/", views.quick_add, name="quick_add"),
]
