from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from comptes.lieux_forms import ChampsLieuMixin, lieu_de_profil, lieu_de_publication

from .images import preparer_image
from .models import Annonce, Categorie

CLASSE = {"class": "champ"}


class AnnonceForm(ChampsLieuMixin, forms.ModelForm):
    class Meta:
        model = Annonce
        fields = ["titre", "categorie", "type_publication", "description", "prix", "negociable", "etat"]
        widgets = {
            "titre": forms.TextInput(attrs={**CLASSE, "placeholder": "Ex. Netter – Atlas d'anatomie humaine"}),
            "categorie": forms.Select(attrs=CLASSE),
            "type_publication": forms.RadioSelect(attrs=CLASSE),
            "description": forms.Textarea(attrs={**CLASSE, "rows": 6, "placeholder": "Édition, état réel, défauts, raison de la vente…"}),
            "prix": forms.NumberInput(attrs={**CLASSE, "min": 0, "step": 500, "inputmode": "numeric"}),
            "etat": forms.Select(attrs=CLASSE),
        }

    def __init__(self, *args, profil=None, **kwargs):
        self.profil = profil
        super().__init__(*args, **kwargs)
        # Seules les catégories « feuilles » (ou sans enfants) sont proposées.
        self.fields["categorie"].queryset = Categorie.objects.select_related("parent").order_by("parent__ordre", "ordre", "nom")
        self.fields["categorie"].empty_label = "Choisir une catégorie"
        self.fields["prix"].required = False  # requis seulement pour une vente ou une location (voir clean)
        self.fields["prix"].help_text = "En francs CFA. Facultatif pour un don ou un échange."
        self.fields["type_publication"].required = False  # défaut : vente (voir clean)
        self.fields["type_publication"].initial = Annonce.VENTE
        # Préremplissage depuis l'annonce en cours, sinon le profil du membre,
        # sinon sa dernière publication (comptes anciens sans ville au profil).
        if self.instance.pk:
            actuel = lieu_de_publication(self.instance)
        elif self.profil is not None:
            actuel = lieu_de_profil(self.profil) or lieu_de_publication(
                self.profil.utilisateur.annonces.first()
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

    def clean(self):
        data = super().clean()
        type_publication = data.get("type_publication") or Annonce.VENTE
        data["type_publication"] = type_publication
        if type_publication in (Annonce.DON, Annonce.ECHANGE):
            data["prix"], data["negociable"] = 0, False
        elif data.get("prix") is None:
            self.add_error("prix", "Indiquez votre prix en FCFA.")
        return data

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
    type = forms.ChoiceField(required=False, choices=[("", "Tous")] + Annonce.TYPES, widget=forms.Select(attrs={**CLASSE, "id": "f-type"}))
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
