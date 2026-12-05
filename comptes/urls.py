from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LogoutView
from django.urls import path, reverse_lazy

from . import views

app_name = "comptes"

urlpatterns = [
    path("inscription/", views.inscription, name="inscription"),
    path("choisir-lieu/", views.choisir_lieu, name="choisir_lieu"),
    path("connexion/", views.Connexion.as_view(), name="connexion"),
    path("deconnexion/", LogoutView.as_view(), name="deconnexion"),
    path("compte/", views.mon_compte, name="mon_compte"),
    path("compte/verification/", views.verification, name="verification"),
    path("membres/<int:pk>/", views.profil_public, name="profil_public"),
    path("signaler/<str:type_cible>/<int:pk>/", views.signaler, name="signaler"),

    # Mot de passe oublié (e-mail)
    path("mot-de-passe/oublie/", auth_views.PasswordResetView.as_view(
        template_name="comptes/mdp/formulaire.html",
        email_template_name="comptes/mdp/email.txt",
        subject_template_name="comptes/mdp/sujet.txt",
        success_url=reverse_lazy("comptes:mdp_envoye"),
    ), name="mdp_oublie"),
    path("mot-de-passe/envoye/", auth_views.PasswordResetDoneView.as_view(template_name="comptes/mdp/envoye.html"), name="mdp_envoye"),
    path("mot-de-passe/reinitialiser/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="comptes/mdp/confirmer.html", success_url=reverse_lazy("comptes:mdp_termine"),
    ), name="mdp_confirmer"),
    path("mot-de-passe/termine/", auth_views.PasswordResetCompleteView.as_view(template_name="comptes/mdp/termine.html"), name="mdp_termine"),

    # Gestion (équipe)
    path("gestion/", views.gestion, name="gestion"),
    path("gestion/validations/", views.gestion_validations, name="gestion_validations"),
    path("gestion/listes/", views.gestion_listes, name="gestion_listes"),
    path("gestion/listes/<str:type_lieu>/<int:pk>/valider/", views.valider_lieu, name="valider_lieu"),
    path("gestion/validations/<int:pk>/carte/", views.carte_image, name="carte_image"),
    path("gestion/validations/<int:pk>/valider/", views.valider, name="valider"),
    path("gestion/validations/<int:pk>/refuser/", views.refuser, name="refuser"),
    path("gestion/telephones/", views.gestion_telephones, name="gestion_telephones"),
    path("gestion/telephones/<int:pk>/confirmer/", views.confirmer_telephone, name="confirmer_telephone"),
    path("gestion/telephones/<int:pk>/refuser-code/", views.refuser_code, name="refuser_code"),
    path("gestion/telephones/<int:pk>/envoyer-code/", views.envoyer_code_secours, name="envoyer_code_secours"),
    path("gestion/telephones/<int:pk>/refuser/", views.refuser_telephone, name="refuser_telephone"),
    path("gestion/mesure/evenements/<int:pk>/renvoyer/", views.renvoyer_evenement, name="renvoyer_evenement"),
    path("gestion/mesure/tester/", views.tester_connexion, name="tester_connexion"),
    path("gestion/signalements/", views.gestion_signalements, name="gestion_signalements"),
    path("gestion/signalements/<int:pk>/traiter/", views.traiter_signalement, name="traiter_signalement"),
    path("gestion/alertes/", views.gestion_alertes, name="gestion_alertes"),
    path("gestion/membres/<int:pk>/avertir/", views.avertir, name="avertir"),
    path("gestion/membres/<int:pk>/suspendre/", views.suspendre, name="suspendre"),
    path("gestion/membres/<int:pk>/lever/", views.lever_suspension, name="lever_suspension"),
]
