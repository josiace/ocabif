from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from comptes.decorators import telephone_requis

from . import services
from .models import Vente


class AvisForm(forms.Form):
    etoiles = forms.TypedChoiceField(
        label="Votre note", coerce=int, choices=[(i, str(i)) for i in range(5, 0, -1)], widget=forms.RadioSelect,
    )
    commentaire = forms.CharField(
        label="Commentaire (facultatif)", max_length=500, required=False,
        widget=forms.Textarea(attrs={"class": "champ", "rows": 3, "placeholder": "Objet conforme ? Rendez-vous respecté ?"}),
    )


@telephone_requis
def noter(request, vente_pk):
    vente = get_object_or_404(Vente.objects.select_related("annonce", "vendeur__profil", "acheteur__profil"), pk=vente_pk)
    if not services.peut_noter(vente, request.user):
        messages.info(request, "Vous ne pouvez pas (ou plus) noter cette vente.")
        return redirect("comptes:mon_compte")
    form = AvisForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.creer_avis(vente, request.user, form.cleaned_data["etoiles"], form.cleaned_data["commentaire"])
        except services.ErreurVente as erreur:
            messages.error(request, str(erreur))
        else:
            messages.success(request, "Merci ! Votre avis sera visible quand l'autre personne aura noté (ou sous 7 jours).")
        return redirect("comptes:mon_compte")
    return render(request, "avis/noter.html", {
        "form": form, "vente": vente, "cible": vente.autre(request.user), "meta_title": "Laisser un avis",
    })
