from django.urls import path, re_path
from django.views.generic import TemplateView

from . import views
from .feeds import FluxAnnonces

app_name = "annonces"


def page(template, titre, description=""):
    return TemplateView.as_view(
        template_name=template, extra_context={"meta_title": f"{titre} | Ocabif", "meta_description": description}
    )


urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("annonces/", views.liste, name="liste"),
    path("annonces/flux.xml", FluxAnnonces(), name="flux"),
    path("annonces/nouvelle/", views.creer, name="creer"),
    path("annonces/<int:pk>/modifier/", views.modifier, name="modifier"),
    path("annonces/<int:pk>/publiee/", views.publiee, name="publiee"),
    path("annonces/<int:pk>/publier/", views.publier, name="publier"),
    path("annonces/<int:pk>/depublier/", views.depublier, name="depublier"),
    path("annonces/<int:pk>/supprimer/", views.supprimer, name="supprimer"),
    path("annonces/<int:pk>/vendu/", views.vendu, name="vendu"),
    path("annonces/<int:pk>/vendu/ok/", views.vente_ok, name="vente_ok"),
    path("annonces/<int:pk>/annuler-vente/", views.annuler_vente, name="annuler_vente"),
    path("mes-annonces/", views.mes_annonces, name="mes_annonces"),
    path("annonces/<int:pk>/apercu.jpg", views.apercu, name="apercu"),
    path("categorie/<slug:slug>/", views.categorie, name="categorie"),
    # URL publique canonique : /annonces/manuel-anatomie-netter-bamako-42/
    re_path(r"^annonces/(?P<slug>[-\w]+)-(?P<pk>\d+)/$", views.detail, name="detail"),

    path("faq/", views.faq, name="faq"),
    path("conditions/", page("pages/conditions.html", "Conditions d'utilisation"), name="conditions"),
    path("a-propos/", page("pages/a-propos.html", "À propos d'Ocabif", "Ocabif : petites annonces d'occasion entre membres vérifiés, au Mali et ailleurs. Inscription gratuite, téléphone et identité confirmés, avis après chaque vente."), name="a_propos"),
    path("confidentialite/", page("pages/confidentialite.html", "Politique de confidentialité"), name="confidentialite"),
    path("mentions-legales/", page("pages/mentions-legales.html", "Mentions légales", "Éditeur du site Ocabif, hébergeur, contact et rôle de la plateforme."), name="mentions_legales"),
    path("securite/", page("pages/securite.html", "Conseils de sécurité", "Comment acheter et vendre d'occasion en toute sécurité, près de chez vous."), name="securite"),
]
