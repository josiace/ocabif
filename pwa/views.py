"""PWA (Progressive Web App) : manifeste, service worker et page hors ligne."""
import hashlib
import json

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import never_cache

# Fichiers dont le contenu change la « version » du cache : modifier l'un d'eux déclenche une mise à jour chez les utilisateurs.
FICHIERS_VERSION = ("css/ocabif.css", "js/ocabif.js")
# Ressources gardées dès l'installation pour que la page hors ligne soit toujours jolie.
PRECACHE = ("css/ocabif.css", "fonts/bricolage-grotesque-latin-wght-normal.woff2", "icons/icon-192.png", "icons/favicon.svg")

_version = None


def version_cache():
    """Empreinte courte des fichiers statiques clés (calculée une fois par processus)."""
    global _version
    if _version is None:
        h = hashlib.sha1(settings.PWA_VERSION.encode())
        for nom in FICHIERS_VERSION:
            chemin = settings.BASE_DIR / "static" / nom
            h.update(chemin.read_bytes() if chemin.exists() else b"")
        h.update(b"sw-3")  # à incrémenter si la logique du service worker change
        _version = h.hexdigest()[:10]
    return _version


@never_cache
def manifeste(request):
    donnees = {
        "id": "/",
        "name": f"{settings.SITE_NAME} — petites annonces de proximité",
        "short_name": settings.SITE_NAME,
        "description": settings.SITE_TAGLINE,
        "lang": "fr",
        "dir": "ltr",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait-primary",
        "background_color": "#1b1f4a",
        "theme_color": "#1b1f4a",
        "categories": ["shopping", "education"],
        "icons": [
            {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": static("icons/icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "Vendre un objet", "short_name": "Vendre", "url": reverse("annonces:creer")},
            {"name": "Explorer les annonces", "short_name": "Explorer", "url": reverse("annonces:liste")},
            {"name": "Mes messages", "short_name": "Messages", "url": reverse("messagerie:liste")},
        ],
    }
    reponse = JsonResponse(donnees, json_dumps_params={"ensure_ascii": False})
    reponse["Content-Type"] = "application/manifest+json; charset=utf-8"
    return reponse


@never_cache
def service_worker(request):
    """Servi à la racine (/sw.js) pour contrôler tout le site ; jamais mis en cache par le navigateur."""
    contexte = {
        "VERSION": version_cache(),
        "PRECACHE": json.dumps([static(p) for p in PRECACHE]),
        "PAGE_HORS_LIGNE": reverse("pwa:hors_ligne"),
        "PAGE_DEMARRAGE": reverse("pwa:demarrage"),
        "STATIC_URL": json.dumps(static("")),
        "MEDIA_URL": json.dumps("/" + settings.MEDIA_URL.strip("/") + "/"),
    }
    reponse = render(request, "pwa/sw.js", contexte, content_type="application/javascript; charset=utf-8")
    reponse["Service-Worker-Allowed"] = "/"
    return reponse


def hors_ligne(request):
    # Précachée par le service worker : identique pour tout le monde, sans donnée personnelle.
    reponse = render(request, "pwa/hors_ligne.html", {"meta_title": "Hors ligne", "SITE_NAME": settings.SITE_NAME})
    reponse["X-Robots-Tag"] = "noindex"
    return reponse


def demarrage(request):
    # Précachée par le service worker : affichée pendant le réveil du serveur (Render gratuit).
    reponse = render(request, "pwa/demarrage.html", {"SITE_NAME": settings.SITE_NAME, "SITE_TAGLINE": settings.SITE_TAGLINE})
    reponse["X-Robots-Tag"] = "noindex"
    return reponse
