import hashlib
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache

def _cle(identifiant):
    return "connexion:" + hashlib.sha256((identifiant or "").strip().lower().encode()).hexdigest()

def est_bloque(identifiant):
    return cache.get(_cle(identifiant), 0) >= settings.CONNEXION_MAX_ECHECS

def _compte_par_email(identifiant):
    # Le champ demande l'e-mail, mais un compte peut avoir un nom d'utilisateur différent (ex. superuser).
    if "@" not in identifiant:
        return None
    return get_user_model().objects.filter(email__iexact=identifiant).order_by("pk").first()


class ConnexionLimitee(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None or est_bloque(username):
            return None
        utilisateur = self._essayer(request, username, password, **kwargs)
        cle = _cle(username)
        if utilisateur is None:
            cache.set(cle, cache.get(cle, 0) + 1, settings.CONNEXION_BLOCAGE_S)
        else:
            cache.delete(cle)
        return utilisateur

    def _essayer(self, request, identifiant, password, **kwargs):
        # L'e-mail d'abord, puis l'identifiant saisi tel quel (nom d'utilisateur accepté aussi).
        compte = _compte_par_email(identifiant)
        if compte:
            utilisateur = super().authenticate(request, username=compte.get_username(), password=password, **kwargs)
            if utilisateur:
                return utilisateur
        return super().authenticate(request, username=identifiant, password=password, **kwargs)
