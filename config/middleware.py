from django.conf import settings
from django.utils import timezone

from comptes.mesure import (
    COOKIE_UTM, COOKIE_UTM_JOURS, ROBOTS_UA, domaine_referent, nettoyer_source,
    source_de_visite, visites_exclues, envoyer_en_arriere_plan,
)
from comptes.models import VisiteJour

import json


class NoIndexMiddleware:
    """Ajoute X-Robots-Tag: noindex sur les pages privées (messagerie, compte, gestion…)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path_info.startswith(tuple(settings.NOINDEX_PREFIXES)):
            response["X-Robots-Tag"] = "noindex, nofollow"
        return response


class HorsLigneMiddleware:
    """Signale au service worker les pages publiques qu'il a le droit de garder pour la lecture hors ligne.

    Jamais : pages privées (préfixes NOINDEX), pages affichant un message flash (« Annonce publiée »…),
    réponses non HTML ou ayant un Cache-Control private/no-store.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.method == "GET"
            and response.status_code == 200
            and response.get("Content-Type", "").startswith("text/html")
            and not request.path_info.startswith(tuple(settings.NOINDEX_PREFIXES))
            and not getattr(getattr(request, "_messages", None), "used", False)
            and "private" not in response.get("Cache-Control", "")
            and "no-store" not in response.get("Cache-Control", "")
        ):
            response["X-Ocabif-Hors-Ligne"] = "1"
        return response


class MesureMiddleware:
    """Mesure d'audience interne, sans IP ni donnée personnelle.

    - Une visite par session et par jour, agrégée par source (utm_source, sinon domaine
      référent, sinon « direct »). Robots et aperçus de liens exclus, staff exclu,
      /sante/, fichiers statiques et images d'aperçu exclus.
    - Attribution : utm_source / utm_content / utm_campaign mémorisés 30 jours dans un
      cookie interne, rattachés au profil à l'inscription.
    - Envoi des événements Growth Copilot en arrière-plan (jamais bloquant pour l'utilisateur).
    """

    EXCLUES = ("/sante/", "/interdit/", "/robots.txt", "/favicon", "/aperçu", "/apercu")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.method == "GET":
            try:
                self._attribution(request, response)
                self._visite(request)
            except Exception:
                pass  # la mesure ne doit jamais casser la page
            if self._peut_envoyer(request):
                envoyer_en_arriere_plan()
        return response

    def _peut_envoyer(self, request):
        return (
            bool(settings.GROWTH_URL and settings.GROWTH_KEY)
            and not request.path_info.startswith(tuple(settings.NOINDEX_PREFIXES))
        )

    def _attribution(self, request, response):
        params = request.GET
        if not (params.get("utm_source") or params.get("utm_content") or params.get("utm_campaign")):
            return
        source = nettoyer_source(params.get("utm_source", ""), settings.VISITE_SOURCE_MAX)
        contenu = nettoyer_source(params.get("utm_content", ""), 60)
        campagne = nettoyer_source(params.get("utm_campaign", ""), 100)
        if not (source or contenu or campagne):
            return
        charge = json.dumps(
            {"s": source, "c": contenu, "k": campagne, "d": timezone.localdate().isoformat()},
            ensure_ascii=False, separators=(",", ":"),
        )
        response.set_cookie(
            COOKIE_UTM, charge, max_age=COOKIE_UTM_JOURS * 24 * 3600,
            samesite="Lax", path="/",
        )

    def _visite(self, request):
        if visites_exclues(request):
            return
        aujourdhui = timezone.localdate().isoformat()
        if request.session.get("visite_jour") == aujourdhui:
            return  # une seule visite par session et par jour
        request.session["visite_jour"] = aujourdhui
        source = source_de_visite(request, settings.VISITE_SOURCE_MAX)
        if not source:
            return
        VisiteJour.compter(aujourdhui, source, maximum=settings.VISITES_SOURCES_MAX)


def _referent(request):  # conservé pour lisibilité des tests
    return domaine_referent(request.META.get("HTTP_REFERER", ""))
