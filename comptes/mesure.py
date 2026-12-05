"""Mesure d'audience et conversions vers Growth Copilot : aucune IP ni donnée personnelle stockée."""
import json
import re
import threading
import time
from datetime import date as date_cls
from datetime import timedelta
from urllib.parse import urlparse
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError

from django.db import connections
from django.db.transaction import on_commit

from django.conf import settings
from django.utils import timezone

from .models import EvenementGrowth

# Robots, aperçus de liens (WhatsApp, Telegram, Facebook…) et outils de supervision.
ROBOTS_UA = re.compile(
    r"bot|crawl|spider|slurp|facebookexternalhit|embedly|quora|outbrain|vkshare|preview"
    r"|whatsapp|telegram|slack|discord|twitterbot|linkedin|python-requests|curl|wget"
    r"|pingdom|uptimerobot|betteruptime|monitor",
    re.IGNORECASE,
)
CARACTERS_SOURCE = re.compile(r"[^a-z0-9._ -]")
COOKIE_UTM = settings.COOKIE_UTM
COOKIE_UTM_JOURS = settings.COOKIE_UTM_JOURS

_verrou_envoi = threading.Lock()


def nettoyer_source(valeur, maximum):
    """Minuscules, caractères sûrs uniquement, longueur limitée (anti-abus)."""
    texte = CARACTERS_SOURCE.sub("", (valeur or "").strip().lower())[:maximum]
    return texte.strip(" .-")


def domaine_referent(referer):
    """Domaine du référent sans « www. », vide si absent ou interne."""
    if not referer:
        return ""
    hote = urlparse(referer).netloc.lower().split("@")[-1].split(":")[0]
    return hote[4:] if hote.startswith("www.") else hote


def source_de_visite(request, maximum):
    """utm_source, sinon domaine référent, sinon « direct » ; jamais vide ni trop longue."""
    source = nettoyer_source(request.GET.get("utm_source", ""), maximum)
    if source:
        return source
    referent = domaine_referent(request.META.get("HTTP_REFERER", ""))
    if referent:
        return nettoyer_source(referent, maximum)
    return "direct"


def visites_exclues(request):
    """Robots, aperçus de liens, staff, /sante/, fichiers statiques et aperçus d'images."""
    chemin = request.path_info
    if chemin.startswith(("/sante/", "/interdit/", "/robots.txt", "/favicon", "/aper")):
        return True
    if chemin.startswith(tuple(settings.NOINDEX_PREFIXES)) and not chemin.startswith("/je-cherche/"):
        return True
    for prefixe in (settings.STATIC_URL, settings.MEDIA_URL):
        if prefixe and chemin.startswith("/" + prefixe.lstrip("/")):
            return True
    agent = request.META.get("HTTP_USER_AGENT", "")
    if ROBOTS_UA.search(agent):
        return True
    if getattr(request, "user", None) is not None and request.user.is_staff:
        return True
    return False


def attribution_du_cookie(request):
    """Lit le cookie d'attribution (source, contenu, campagne) s'il a moins de 30 jours."""
    brut = request.COOKIES.get(COOKIE_UTM, "")
    try:
        donnees = json.loads(brut)
        jour = date_cls.fromisoformat(donnees.get("d", ""))
        if (timezone.localdate() - jour).days > COOKIE_UTM_JOURS:
            return {}
        return {
            "source_inscription": str(donnees.get("s", ""))[:60],
            "contenu_inscription": str(donnees.get("c", ""))[:60],
            "campagne_inscription": str(donnees.get("k", ""))[:100],
        }
    except (ValueError, TypeError, AttributeError):
        return {}


def rattacher_a_l_inscription(utilisateur, request):
    """Rattache l'attribution mémorisée au profil, à l'inscription."""
    donnees = attribution_du_cookie(request)
    if not donnees:
        return
    profil = utilisateur.profil
    for champ, valeur in donnees.items():
        setattr(profil, champ, valeur)
    profil.save(update_fields=list(donnees.keys()))


# ---------- événements Growth Copilot ----------


def config_ok():
    return bool(settings.GROWTH_URL and settings.GROWTH_KEY)


def enregistrer_evenement(utilisateur, kind):
    """Met l'événement en file, un seul de chaque type par membre, à vie.

    event_id déterministe (« signup-<id> », « annonce-<id> ») : get_or_create garantit
    l'unicité. Le staff n'est jamais compté. L'envoi est déclenché après l'enregistrement
    (transaction.on_commit) : jamais d'appel réseau ni de requête pendant la requête.
    """
    if getattr(utilisateur, "is_staff", False):
        return None
    profil = getattr(utilisateur, "profil", None)
    code = (profil.contenu_inscription if profil else "")[:60]
    evenement, _ = EvenementGrowth.objects.get_or_create(
        event_id=f"{kind}-{utilisateur.pk}",
        defaults={
            "kind": kind[:20], "code": code, "utilisateur": utilisateur,
            "prochaine_tentative": timezone.now(),
        },
    )
    on_commit(lambda: declencher_envoi(immediat=True))
    return evenement


def _post(url, charge, delai_s):
    """POST JSON ; renvoie (ok, code_http, texte_erreur). Jamais d'exception."""
    try:
        requete = urlrequest.Request(
            url, data=json.dumps(charge).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urlrequest.urlopen(requete, timeout=delai_s) as reponse:
            return True, reponse.status, ""
    except HTTPError as erreur:
        return False, erreur.code, f"HTTP {erreur.code}"
    except (URLError, TimeoutError, OSError) as erreur:
        return False, None, str(erreur)[:200]


def envoyer_evenement(evenement):
    """Envoie un événement ; met à jour son statut sans jamais lever d'exception."""
    if not config_ok():
        return False
    ok, _, erreur = _post(
        f"{settings.GROWTH_URL}/api/conversion/",
        {"key": settings.GROWTH_KEY, "code": evenement.code, "kind": evenement.kind,
         "event_id": evenement.event_id},
        settings.GROWTH_DELAI_S,
    )
    evenement.tentatives += 1
    if ok:
        evenement.statut, evenement.envoye_le, evenement.derniere_erreur = (
            EvenementGrowth.ENVOYE, timezone.now(), ""
        )
        evenement.prochaine_tentative = None
    else:
        evenement.statut = EvenementGrowth.ECHEC
        evenement.derniere_erreur = erreur
        # Nouvelles tentatives espacées : 5 min, 15 min, 1 h, puis toutes les 6 h.
        delais = [5, 15, 60, 360, 360]
        attente = delais[min(evenement.tentatives - 1, len(delais) - 1)]
        evenement.prochaine_tentative = timezone.now() + timedelta(minutes=attente)
    evenement.save()
    return ok


def a_envoyer():
    return EvenementGrowth.objects.filter(statut=EvenementGrowth.EN_ATTENTE).exists() or (
        EvenementGrowth.objects.filter(
            statut=EvenementGrowth.ECHEC, prochaine_tentative__lte=timezone.now()
        ).exists()
    )


def envoyer_en_attente(limite=10):
    """Envoie les événements dus (attente ou échec arrivé à terme). Renvoie (envoyés, échecs)."""
    if not config_ok():
        return (0, 0)
    du = EvenementGrowth.objects.filter(
        statut=EvenementGrowth.EN_ATTENTE, prochaine_tentative__lte=timezone.now()
    )[:limite]
    envois, echecs = 0, 0
    for evenement in du:
        if envoyer_evenement(evenement):
            envois += 1
        else:
            echecs += 1
    retards = EvenementGrowth.objects.filter(
        statut=EvenementGrowth.ECHEC, prochaine_tentative__lte=timezone.now()
    )[: limite - envois - echecs]
    for evenement in retards:
        if envoyer_evenement(evenement):
            envois += 1
        else:
            echecs += 1
    return (envois, echecs)


_derniere_verification = 0.0  # epoch : une vérification de la file au plus toutes les 5 min par processus
INTERVALLE_VERIFICATION_S = 5 * 60


def declencher_envoi(immediat=False):
    """Déclenche la vérification de la file dans un thread (daemon), sans jamais bloquer.

    La requête de l'utilisateur n'interroge jamais la base pour cela : après un
    enregistrement (immediat=True, via transaction.on_commit) l'envoi part sans condition ;
    sinon, au plus une vérification toutes les 5 minutes par processus. La connexion à la
    base ouverte par le thread est fermée à la fin de celui-ci.
    """
    global _derniere_verification
    if not config_ok():
        return
    maintenant = time.monotonic()
    if not immediat and maintenant - _derniere_verification < INTERVALLE_VERIFICATION_S:
        return
    _derniere_verification = maintenant
    if not _verrou_envoi.acquire(blocking=False):
        return  # un envoi est déjà en cours
    def travail():
        try:
            if immediat or a_envoyer():
                envoyer_en_attente()
        finally:
            _verrou_envoi.release()
            connections.close_all()  # le thread ne garde aucune connexion ouverte
    threading.Thread(target=travail, daemon=True).start()


def tester_connexion():
    """Bouton « Tester la connexion » : appelle /api/ping/ ; renvoie (ok, message)."""
    if not config_ok():
        return (False, "GROWTH_URL ou GROWTH_KEY non configuré : rien n'est envoyé.")
    try:
        requete = urlrequest.Request(f"{settings.GROWTH_URL}/api/ping/?key={settings.GROWTH_KEY}")
        with urlrequest.urlopen(requete, timeout=15) as reponse:
            corps = json.loads(reponse.read().decode("utf-8") or "{}")
        if corps.get("ok"):
            return (True, f"Connexion réussie : projet « {corps.get('projet', '?')} ».")
        return (False, "Réponse inattendue de Growth Copilot.")
    except HTTPError as erreur:
        if erreur.code == 403:
            return (False, "Clé refusée par Growth Copilot (clé inconnue).")
        return (False, f"Erreur HTTP {erreur.code}.")
    except (URLError, TimeoutError, OSError, ValueError) as erreur:
        return (False, f"Connexion impossible : {str(erreur)[:150]}")
