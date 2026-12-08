from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def telephone_requis(vue):
    """Réserve une vue aux membres au téléphone confirmé et non suspendus (la carte n'est plus exigée)."""

    @login_required
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        profil = request.user.profil
        if profil.suspendu:
            messages.error(
                request,
                "Votre compte est suspendu : vous pouvez consulter le site mais pas publier, contacter ou noter. "
                "Écrivez-nous pour contester.",
            )
            return redirect("comptes:mon_compte")
        if not profil.telephone_verifie:
            messages.info(request, "Confirmez votre numéro de téléphone pour continuer.")
            return redirect("comptes:verification")
        return vue(request, *args, **kwargs)

    return enveloppe


def membre_actif_requis(vue):
    """Compte actif : téléphone confirmé, ou période provisoire de VERIF_PROVISOIRE_H (téléphone pas encore confirmé)."""

    @login_required
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        profil = request.user.profil
        if profil.suspendu:
            messages.error(
                request,
                "Votre compte est suspendu : vous pouvez consulter le site mais pas publier, contacter ou noter. "
                "Écrivez-nous pour contester.",
            )
            return redirect("comptes:mon_compte")
        if not (profil.telephone_verifie or profil.en_verification_provisoire):
            messages.info(request, "Confirmez votre numéro de téléphone pour continuer.")
            return redirect("comptes:verification")
        return vue(request, *args, **kwargs)

    return enveloppe
