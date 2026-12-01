from django.urls import path

from . import views

app_name = "messagerie"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("demarrer/<int:annonce_pk>/", views.demarrer, name="demarrer"),
    path("<int:pk>/", views.conversation, name="conversation"),
    path("<int:pk>/nouveaux/", views.nouveaux, name="nouveaux"),
    path("<int:pk>/rouvrir/", views.rouvrir, name="rouvrir"),
]
