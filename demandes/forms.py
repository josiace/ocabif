from django import forms
from django.core.exceptions import ValidationError

from annonces.models import Categorie
from comptes.lieux_forms import ChampsLieuMixin, lieu_de_profil, lieu_de_publication

from .models import Demande

CLASSE = {"class": "champ"}


class DemandeForm(ChampsLieuMixin, forms.ModelForm):
    # « Je cherche » : le quartier aide à préciser, il n'est jamais obligatoire.
    quartier_facultatif_toujours = True

    class Meta:
        model = Demande
        fields = ["titre", "categorie", "description", "budget_max"]
        widgets = {
            "titre": forms.TextInput(attrs={**CLASSE, "placeholder": "Ex. Atlas d'anatomie Netter, édition récente"}),
            "categorie": forms.Select(attrs=CLASSE),
            "description": forms.Textarea(attrs={**CLASSE, "rows": 5, "placeholder": "Précisez : édition, état accepté, marque, taille, urgence…"}),
            "budget_max": forms.NumberInput(attrs={**CLASSE, "min": 0, "step": 500, "inputmode": "numeric"}),
        }
        labels = {"budget_max": "Budget maximum en FCFA (facultatif)"}

    def __init__(self, *args, profil=None, **kwargs):
        self.profil = profil
        super().__init__(*args, **kwargs)
        self.fields["categorie"].queryset = Categorie.objects.select_related("parent").order_by("parent__ordre", "ordre", "nom")
        self.fields["categorie"].empty_label = "Choisir une catégorie"
        # Préremplissage depuis la recherche en cours, sinon le profil du membre,
        # sinon sa dernière recherche (comptes anciens sans ville au profil).
        if self.instance.pk:
            actuel = lieu_de_publication(self.instance)
        elif self.profil is not None:
            actuel = lieu_de_profil(self.profil) or lieu_de_publication(
                self.profil.utilisateur.demandes.first()
            )
        else:
            actuel = None
        if actuel and actuel[1]:
            self.initial.setdefault("pays", actuel[0])
            self.initial.setdefault("ville", str(actuel[1]))
            if actuel[2]:
                self.initial.setdefault("quartier", str(actuel[2]))
        self._construire_listes(actuel)

    def save(self, commit=True):
        objet = super().save(commit=False)
        self.resoudre_lieux()  # ville / quartier « Autre » créés ici seulement, formulaire entièrement valide
        objet.pays = self.cleaned_data.get("pays_obj")
        objet.ville = self.cleaned_data.get("ville_obj")
        objet.quartier = self.cleaned_data.get("quartier_obj")
        if commit:
            objet.save()
        return objet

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
