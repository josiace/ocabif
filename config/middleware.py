from django.conf import settings
from django.utils import timezone

from comptes.mesure import (
    COOKIE_UTM, COOKIE_UTM_JOURS, ROBOTS_UA, nettoyer_source,
    source_de_visite, visites_exclues, declencher_envoi,
)
from comptes.models import VisiteJour

import json
from datetime import timedelta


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

    Une visite est comptée uniquement pour : une requête GET, une réponse 200 en HTML,
    une page réelle, un navigateur non robot. Exclusions : /sante/, pages privées hors
    pages d'arrivée (/connexion/, /inscription/ comptées), /robots.txt, /sitemap.xml,
    sw.js, manifeste, fichiers statiques et médias, aperçus d'images, robots et outils
    de supervision, staff.

    Déduplication : un simple cookie de date (une visite par navigateur et par jour),
    pas de session en base. L'envoi Growth Copilot n'interroge jamais la base pendant
    la requête : vérification de la file au plus toutes les 5 minutes par processus.
    """

    EXCLUES_CHEMINS = (
        "/sante/", "/interdit/", "/robots.txt", "/sitemap.xml", "/favicon",
        "/aperçu", "/apercu", "/sw.js", "/manifest.webmanifest", "/admin/",
        "/gestion/", "/static/", "/media/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.method == "GET":
            try:
                self._attribution(request, response)
                self._visite(request, response)
            except Exception:
                pass  # la mesure ne doit jamais casser la page
            declencher_envoi()  # au plus une vérification de la file toutes les 5 min par processus
        return response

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

    def _visite(self, request, response):
        # Page réelle uniquement : 200 en HTML (exclut 404, redirections, fichiers).
        if response.status_code != 200 or not response.get("Content-Type", "").startswith("text/html"):
            return
        chemin = request.path_info
        if chemin.startswith(self.EXCLUES_CHEMINS):
            return
        agent = request.META.get("HTTP_USER_AGENT", "")
        if ROBOTS_UA.search(agent):
            return
        if getattr(request, "user", None) is not None and request.user.is_staff:
            return
        # Déduplication par cookie de date : une visite par navigateur et par jour.
        aujourdhui = timezone.localdate().isoformat()
        if request.COOKIES.get(settings.COOKIE_VISITE) == aujourdhui:
            return
        response.set_cookie(
            settings.COOKIE_VISITE, aujourdhui, max_age=24 * 3600,
            samesite="Lax", path="/",
        )
        source = source_de_visite(request, settings.VISITE_SOURCE_MAX)
        if not source:
            return
        VisiteJour.compter(aujourdhui, source, maximum=settings.VISITES_SOURCES_MAX)
