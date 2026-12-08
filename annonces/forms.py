from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from comptes.lieux_forms import ChampsLieuMixin, lieu_de_profil, lieu_de_publication
from comptes.models import Quartier, Ville

from .images import preparer_image
from .models import Annonce, Categorie

CLASSE = {"class": "champ"}


class AnnonceForm(ChampsLieuMixin, forms.ModelForm):
    class Meta:
        model = Annonce
        fields = ["titre", "categorie", "description", "prix", "negociable", "etat"]
        widgets = {
            "titre": forms.TextInput(attrs={**CLASSE, "placeholder": "Ex. Netter – Atlas d'anatomie humaine", "minlength": 5}),
            "categorie": forms.Select(attrs=CLASSE),
            "description": forms.Textarea(attrs={**CLASSE, "rows": 6, "placeholder": "Édition, état réel, défauts, raison de la vente…", "minlength": 15}),
            "prix": forms.NumberInput(attrs={**CLASSE, "min": 0, "step": 500, "inputmode": "numeric"}),
            "etat": forms.Select(attrs=CLASSE),
        }

    def __init__(self, *args, profil=None, **kwargs):
        self.profil = profil
        super().__init__(*args, **kwargs)
        # Seules les catégories « feuilles » (ou sans enfants) sont proposées.
        self.fields["categorie"].queryset = Categorie.objects.select_related("parent").order_by("parent__ordre", "ordre", "nom")
        self.fields["categorie"].empty_label = "Choisir une catégorie"
        self.fields["description"].required = False
        self.fields["description"].help_text = (
            "Facultative : si vous la laissez vide, nous la rédigeons à partir du titre, de l'état et de la ville."
        )
        self.fields["etat"].required = False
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
            self.lieu_predefini = self._libelle_lieu(actuel[1], actuel[2])
        self._construire_listes(actuel)

    def _libelle_lieu(self, ville_pk, quartier_pk):
        ville = Ville.objects.filter(pk=ville_pk).first()
        if ville is None:
            return ""
        quartier = Quartier.objects.filter(pk=quartier_pk, ville=ville).first() if quartier_pk else None
        return f"{quartier.nom}, {ville.nom}" if quartier else ville.nom

    @property
    def lieu_en_erreur(self):
        return any(self.errors.get(c) for c in ("pays", "ville", "ville_autre", "quartier", "quartier_autre"))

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
        if description and len(description) < 15:
            raise ValidationError("Décrivez l'objet en quelques mots (15 caractères minimum).")
        return description

    def clean(self):
        data = super().clean()
        if not data.get("etat"):
            data["etat"] = "bon"
        if not (data.get("description") or "").strip():
            data["description"] = self._description_automatique(data)
        return data

    def _description_automatique(self, data):
        """Description de secours rédigée à partir du titre, de l'état et de la ville."""
        etat = dict(Annonce.ETATS).get(data.get("etat") or "bon", "").lower()
        morceaux = [data.get("titre") or "", etat]
        ville = data.get("ville_obj")
        nom_ville = ville.nom if ville is not None else data.get("ville_saisie") or ""
        if nom_ville:
            morceaux.append(f"à {nom_ville}")
        return ", ".join(m for m in morceaux if m) + "."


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
