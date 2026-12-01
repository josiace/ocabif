from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from .images import preparer_image
from .models import Annonce, Categorie

CLASSE = {"class": "champ"}


class AnnonceForm(forms.ModelForm):
    class Meta:
        model = Annonce
        fields = ["titre", "categorie", "description", "prix", "negociable", "etat", "ville", "lieu"]
        widgets = {
            "titre": forms.TextInput(attrs={**CLASSE, "placeholder": "Ex. Netter – Atlas d'anatomie humaine"}),
            "categorie": forms.Select(attrs=CLASSE),
            "description": forms.Textarea(attrs={**CLASSE, "rows": 6, "placeholder": "Édition, état réel, défauts, raison de la vente…"}),
            "prix": forms.NumberInput(attrs={**CLASSE, "min": 0, "step": 500, "inputmode": "numeric"}),
            "etat": forms.Select(attrs=CLASSE),
            "ville": forms.TextInput(attrs=CLASSE),
            "lieu": forms.TextInput(attrs={**CLASSE, "placeholder": "Ex. FMOS, Badalabougou, cité universitaire"}),
        }
        labels = {"lieu": "Quartier ou campus (facultatif)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Seules les catégories « feuilles » (ou sans enfants) sont proposées.
        self.fields["categorie"].queryset = Categorie.objects.select_related("parent").order_by("parent__ordre", "ordre", "nom")
        self.fields["categorie"].empty_label = "Choisir une catégorie"

    def clean_titre(self):
        titre = " ".join(self.cleaned_data["titre"].split())
        if len(titre) < 5:
            raise ValidationError("Le titre doit faire au moins 5 caractères.")
        return titre

    def clean_description(self):
        description = self.cleaned_data["description"].strip()
        if len(description) < 15:
            raise ValidationError("Décrivez l'objet en quelques mots (15 caractères minimum).")
        return description


def valider_photos(fichiers, deja_presentes=0):
    """Valide et convertit les photos envoyées. Renvoie la liste de ContentFile."""
    restantes = settings.MAX_PHOTOS_PAR_ANNONCE - deja_presentes
    if len(fichiers) > max(restantes, 0):
        raise ValidationError(
            f"{settings.MAX_PHOTOS_PAR_ANNONCE} photos maximum par annonce "
            f"(il vous reste {max(restantes, 0)} emplacement(s))."
        )
    return [preparer_image(f, nom="photo") for f in fichiers]


class RechercheForm(forms.Form):
    q = forms.CharField(required=False, max_length=80)
    categorie = forms.CharField(required=False)
    prix_min = forms.IntegerField(required=False, min_value=0, widget=forms.NumberInput(attrs={**CLASSE, "id": "f-min", "inputmode": "numeric"}))
    prix_max = forms.IntegerField(required=False, min_value=0, widget=forms.NumberInput(attrs={**CLASSE, "id": "f-max", "inputmode": "numeric"}))
    etat = forms.ChoiceField(required=False, choices=[("", "Tous")] + Annonce.ETATS, widget=forms.Select(attrs={**CLASSE, "id": "f-etat"}))
    lieu = forms.CharField(required=False, max_length=60)
    tri = forms.ChoiceField(
        required=False,
        choices=[("", "Plus récentes"), ("prix_asc", "Prix croissant"), ("prix_desc", "Prix décroissant")],
        widget=forms.Select(attrs={**CLASSE, "id": "f-tri"}),
    )


class VenteForm(forms.Form):
    acheteur = forms.CharField()  # id d'un acheteur, ou "ailleurs"
