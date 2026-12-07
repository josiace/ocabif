from django.conf import settings
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import include, path, re_path
from django.views.static import serve

from annonces import views as annonces_views
from annonces.sitemaps import SITEMAPS
from demandes.sitemaps import DemandesSitemap

handler404 = "annonces.views.erreur_404"
handler500 = "annonces.views.erreur_500"

admin.site.site_header = "Ocabif — administration"
admin.site.site_title = "Ocabif"


def sante(request):
    """Page de health-check pour le cron de keep-alive.

    Volontairement sans accès base de données, sans session, sans template :
    elle sert uniquement à maintenir le serveur éveillé sans réveiller la base.
    """
    return HttpResponse(
        "ok",
        content_type="text/plain",
        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"},
    )


urlpatterns = [
    path("sante/", sante, name="sante"),
    path("admin/", admin.site.urls),
    path("robots.txt", annonces_views.robots_txt, name="robots"),
    path("sitemap.xml", sitemap, {"sitemaps": {**SITEMAPS, "demandes": DemandesSitemap}}, name="sitemap"),
    path("messages/", include("messagerie.urls")),
    path("avis/", include("avis.urls")),
    path("pub/", include("pub.urls")),
    path("", include("demandes.urls")),
    path("llms.txt", annonces_views.llms_txt, name="llms"),
    path("", include("pwa.urls")),
    path("", include("comptes.urls")),
    path("", include("annonces.urls")),
]

if settings.SERVE_MEDIA:
    # MVP : Django sert les photos publiques. À remplacer par un stockage objet/CDN à terme.
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
