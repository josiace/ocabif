from django.urls import path

from . import views

app_name = "avis"

urlpatterns = [
    path("vente/<int:vente_pk>/noter/", views.noter, name="noter"),
]
