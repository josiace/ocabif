from django.conf import settings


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
