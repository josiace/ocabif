from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.text import slugify

from comptes.lieux_forms import ChampsLieuMixin, lieu_de_profil, lieu_de_publication

from .images import preparer_image
from .models import Annonce, Categorie

CLASSE = {"class": "champ"}


def _mots(texte):
    mots = set()
    for m in slugify(texte).split("-"):
        if len(m) > 3:
            mots.add(m[:-1] if len(m) > 4 and m.endswith("s") else m)
            if m[0] in "dl" and len(m) > 4:  # élisions : « d'anatomie » → « danatomie »
                n = m[1:]
                mots.add(n[:-1] if len(n) > 4 and n.endswith("s") else n)
    return mots


def categorie_devinee(titre):
    """Catégorie « feuille » dont le nom ressemble le plus au titre, sinon None."""
    cherche = _mots(titre)
    meilleure, meilleur_score = None, 0
    for categorie in Categorie.objects.select_related("parent").prefetch_related("enfants"):
        if categorie.enfants.all():
            continue
        reference = _mots(f"{categorie.parent.nom if categorie.parent else ''} {categorie.nom}")
        score = len(cherche & reference)
        if score > meilleur_score:
            meilleure, meilleur_score = categorie, score
    return meilleure


def description_auto(categorie, etat):
    """Description correcte par défaut, pour ne pas bloquer la publication."""
    etat_txt = dict(Annonce.ETATS).get(etat) or "Bon état"
    return f"{etat_txt} — {categorie.nom.lower()} à récupérer près de chez vous. Écrivez-moi pour plus de détails."


class AnnonceForm(ChampsLieuMixin, forms.ModelForm):
    class Meta:
        model = Annonce
        fields = ["titre", "categorie", "description", "prix", "negociable", "etat"]
        widgets = {
            "titre": forms.TextInput(attrs={**CLASSE, "placeholder": "Ex. Netter – Atlas d'anatomie humaine"}),
            "categorie": forms.Select(attrs=CLASSE),
            "description": forms.Textarea(attrs={**CLASSE, "rows": 6, "placeholder": "Édition, état réel, défauts, raison de la vente…"}),
            "prix": forms.NumberInput(attrs={**CLASSE, "min": 0, "step": 500, "inputmode": "numeric"}),
            "etat": forms.Select(attrs=CLASSE),
        }

    def __init__(self, *args, profil=None, suite=None, **kwargs):
        self.profil = profil
        super().__init__(*args, **kwargs)
        if "description" in self.fields:
            self.fields["description"].required = False
            self.fields["description"].help_text = "Facultative : on en rédige une pour vous si vous la laissez vide."
        if suite is not None and not self.instance.pk:
            self.initial.setdefault("categorie", suite.categorie_id)
            self.initial.setdefault("etat", suite.etat)
        # Seules les catégories « feuilles » (ou sans enfants) sont proposées.
        self.fields["categorie"].queryset = Categorie.objects.select_related("parent").order_by("parent__ordre", "ordre", "nom")
        self.fields["categorie"].empty_label = "Choisir une catégorie"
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
        objet.pays = self.cleaned_data.get("pays_obj")
        objet.ville = self.cleaned_data.get("ville_obj")
        objet.quartier = self.cleaned_data.get("quartier_obj")
        if not (objet.description or "").strip():
            objet.description = description_auto(objet.categorie, objet.etat)
        if commit:
            objet.save()
        return objet

    def clean_titre(self):
        titre = " ".join(self.cleaned_data["titre"].split())
        if len(titre) < 5:
            raise ValidationError("Le titre doit faire au moins 5 caractères.")
        return titre

    def clean_description(self):
        description = " ".join(self.cleaned_data.get("description", "").split())
        if description and len(description) < 15:
            raise ValidationError("Décrivez l'objet en quelques mots (15 caractères minimum).")
        return description


class ExpressForm(AnnonceForm):
    """Publication express : photo, titre, prix — catégorie déduite du titre,
    état et lieu préremplis, description rédigée automatiquement."""

    class Meta(AnnonceForm.Meta):
        fields = ["titre", "categorie", "prix"]
        widgets = {k: v for k, v in AnnonceForm.Meta.widgets.items() if k in ("titre", "categorie", "prix")}


    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["categorie"].required = False
        self.fields["categorie"].help_text = "Déduite du titre — corrigez-la si besoin."

    def clean(self):
        data = super().clean()
        if not data.get("categorie"):
            data["categorie"] = categorie_devinee(data.get("titre") or "")
            if data["categorie"] is None:
                self.add_error("categorie", "Choisissez la catégorie la plus proche.")
        return data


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
