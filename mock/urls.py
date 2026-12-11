from django.urls import path

from . import views

app_name = "mock"

urlpatterns = [
    path("", views.exam_list, name="list"),
    path("import/", views.import_page, name="import"),
    path("import/upload/", views.upload, name="upload"),
    path("import/status/", views.import_status, name="import_status"),
    path("attempt/<int:pk>/", views.take, name="take"),
    path("attempt/<int:pk>/save/", views.save, name="save"),
    path("attempt/<int:pk>/submit/", views.submit, name="submit"),
    path("attempt/<int:pk>/result/", views.result, name="result"),
    path("question/<int:pk>/explain/", views.explain_question, name="explain"),
    path("<slug:slug>/", views.exam_detail, name="detail"),
    path("<slug:slug>/reset/", views.reset, name="reset"),
    path("<slug:slug>/paper.pdf", views.paper_pdf, name="paper"),
    path("<slug:slug>/audio/", views.audio, name="audio"),
    path("<slug:slug>/<str:kind>/start/", views.start, name="start"),
]
