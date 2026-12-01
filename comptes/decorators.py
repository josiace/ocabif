from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def verifie_requis(vue):
    """Réserve une vue aux comptes vérifiés et non suspendus."""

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
        if not profil.est_verifie:
            messages.info(request, "Vérifiez votre compte (téléphone et carte d'étudiant) pour continuer.")
            return redirect("comptes:verification")
        return vue(request, *args, **kwargs)

    return enveloppe
