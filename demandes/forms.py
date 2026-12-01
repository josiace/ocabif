from django import forms
from django.core.exceptions import ValidationError

from annonces.models import Categorie

from .models import Demande

CLASSE = {"class": "champ"}


class DemandeForm(forms.ModelForm):
    class Meta:
        model = Demande
        fields = ["titre", "categorie", "description", "budget_max", "ville", "lieu"]
        widgets = {
            "titre": forms.TextInput(attrs={**CLASSE, "placeholder": "Ex. Atlas d'anatomie Netter, édition récente"}),
            "categorie": forms.Select(attrs=CLASSE),
            "description": forms.Textarea(attrs={**CLASSE, "rows": 5, "placeholder": "Précisez : édition, état accepté, marque, taille, urgence…"}),
            "budget_max": forms.NumberInput(attrs={**CLASSE, "min": 0, "step": 500, "inputmode": "numeric"}),
            "ville": forms.TextInput(attrs=CLASSE),
            "lieu": forms.TextInput(attrs={**CLASSE, "placeholder": "Ex. FMOS, Badalabougou, cité universitaire"}),
        }
        labels = {"lieu": "Quartier ou campus (facultatif)", "budget_max": "Budget maximum en FCFA (facultatif)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["categorie"].queryset = Categorie.objects.select_related("parent").order_by("parent__ordre", "ordre", "nom")
        self.fields["categorie"].empty_label = "Choisir une catégorie"

    def clean_titre(self):
        titre = " ".join(self.cleaned_data["titre"].split())
        if len(titre) < 5:
            raise ValidationError("Le titre doit faire au moins 5 caractères.")
        return titre

    def clean_description(self):
        description = self.cleaned_data["description"].strip()
        if len(description) < 10:
            raise ValidationError("Expliquez ce que vous cherchez en quelques mots (10 caractères minimum).")
        return description


class RechercheDemandeForm(forms.Form):
    q = forms.CharField(required=False, max_length=80)
    categorie = forms.CharField(required=False)
