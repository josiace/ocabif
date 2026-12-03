import hashlib
from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache

def _cle(identifiant):
    return "connexion:" + hashlib.sha256((identifiant or "").strip().lower().encode()).hexdigest()

def est_bloque(identifiant):
    return cache.get(_cle(identifiant), 0) >= settings.CONNEXION_MAX_ECHECS

class ConnexionLimitee(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None or est_bloque(username):
            return None
        utilisateur = super().authenticate(request, username=username, password=password, **kwargs)
        cle = _cle(username)
        if utilisateur is None:
            cache.set(cle, cache.get(cle, 0) + 1, settings.CONNEXION_BLOCAGE_S)
        else:
            cache.delete(cle)
        return utilisateur
