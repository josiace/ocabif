from django.db.models import F
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404

from .models import CarteProjet


def clic(request, pk):
    """Compte le clic (donnée utile pour mesurer l'effet des cartes) puis redirige."""
    carte = get_object_or_404(CarteProjet, pk=pk, actif=True)
    CarteProjet.objects.filter(pk=pk).update(clics=F("clics") + 1)
    return HttpResponseRedirect(carte.lien)
