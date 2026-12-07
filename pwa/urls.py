from django.urls import path

from . import views

app_name = "pwa"
urlpatterns = [
    path("manifest.webmanifest", views.manifeste, name="manifeste"),
    path("sw.js", views.service_worker, name="sw"),
    path("hors-ligne/", views.hors_ligne, name="hors_ligne"),
    path("demarrage/", views.demarrage, name="demarrage"),
]
