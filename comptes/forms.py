from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from annonces.images import preparer_image

from .backends import est_bloque
from .lieux import capitaliser, trouver_ou_creer
from .lieux_forms import ChampsLieuMixin
from .models import Filiere, Pays, Profil, Signalement
from .phone import normaliser_telephone

User = get_user_model()
CLASSE = {"class": "champ"}
AUTRE = "autre"


class InscriptionForm(ChampsLieuMixin):
    type_compte = forms.ChoiceField(
        label="Je suis", choices=Profil.TYPES_COMPTE, widget=forms.RadioSelect(attrs={"data-bascule-type": "1"}),
        error_messages={"required": "Choisissez : étudiant ou particulier."},
    )
    first_name = forms.CharField(label="Prénom", max_length=60, widget=forms.TextInput(attrs={**CLASSE, "autocomplete": "given-name"}))
    last_name = forms.CharField(label="Nom", max_length=60, widget=forms.TextInput(attrs={**CLASSE, "autocomplete": "family-name"}))
    email = forms.EmailField(label="E-mail", widget=forms.EmailInput(attrs={**CLASSE, "autocomplete": "email"}))
    telephone = forms.CharField(
        label="Téléphone (WhatsApp ou mobile)",
        widget=forms.TextInput(attrs={**CLASSE, "inputmode": "tel", "placeholder": "70 12 34 56 ou +33 6 12 34 56 78", "autocomplete": "tel"}),
    )
    filiere = forms.ChoiceField(
        label="Filière / établissement", choices=[("", "Choisir…")], required=False, widget=forms.Select(attrs=CLASSE),
        help_text="Pour les étudiants. Filière absente de la liste ? Choisissez « Autre » : elle sera proposée aux membres suivants après validation.",
    )
    filiere_autre = forms.CharField(label="Votre filière", max_length=80, required=False, widget=forms.TextInput(attrs={**CLASSE}))
    password1 = forms.CharField(label="Mot de passe", strip=False, widget=forms.PasswordInput(attrs={**CLASSE, "autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirmer le mot de passe", strip=False, widget=forms.PasswordInput(attrs={**CLASSE, "autocomplete": "new-password"}))
    accepte = forms.BooleanField(label="J'accepte les conditions d'utilisation et la politique de confidentialité")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._construire_listes(None)
        # Filières validées uniquement : les ajouts « Autre » attendent la validation de l'équipe.
        self.fields["filiere"].choices = [("", "Choisir…")] + [
            (str(f.pk), f.nom) for f in Filiere.objects.filter(validee=True)
        ] + [(AUTRE, "Autre (ajouter…)")]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            raise ValidationError("Un compte existe déjà avec cet e-mail.")
        return email

    def clean_telephone(self):
        numero = normaliser_telephone(self.cleaned_data["telephone"])
        if Profil.objects.filter(telephone=numero).exists():
            raise ValidationError("Ce numéro est déjà utilisé par un autre compte.")
        return numero

    def clean(self):
        data = super().clean()  # pays / ville / quartier résolus et contrôlés par ChampsLieuMixin
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Les mots de passe ne correspondent pas.")
        elif p1:
            try:
                validate_password(p1, User(username=data.get("email", ""), email=data.get("email", ""), first_name=data.get("first_name", ""), last_name=data.get("last_name", "")))
            except ValidationError as erreur:
                self.add_error("password1", erreur)
        if data.get("type_compte") == Profil.PARTICULIER:
            # Filière facultative pour les particuliers : une valeur saisie est conservée, une valeur vide aussi.
            valeur, saisie = data.get("filiere") or "", (data.get("filiere_autre") or "").strip()
            if valeur == AUTRE and saisie:
                data["filiere_resolue"] = ("nouvelle", capitaliser(saisie))
            elif valeur and valeur != AUTRE:
                data["filiere_resolue"] = ("existante", valeur)
            else:
                data["filiere_resolue"] = None
        else:
            self._resoudre_choix(data, None, "filiere", "filiere_autre", "filiere_resolue", "Indiquez votre filière.", "Choisissez votre filière.")
        return data

    def _resoudre_choix(self, data, champ_pays, champ_liste, champ_autre, cle_resolue, erreur_autre, erreur_vide):
        """Résout un choix « liste ou Autre » : renvoie ("existante", pk) ou ("nouvelle", nom)."""
        valeur, saisie = data.get(champ_liste) or "", (data.get(champ_autre) or "").strip()
        if valeur == AUTRE:
            if not saisie:
                self.add_error(champ_autre, erreur_autre)
            elif not data.get(champ_pays or "x") and champ_pays:
                self.add_error(champ_liste, "Choisissez d'abord votre pays.")
            else:
                data[cle_resolue] = ("nouvelle", capitaliser(saisie))
        elif valeur:
            data[cle_resolue] = ("existante", valeur)
        else:
            self.add_error(champ_liste, erreur_vide)

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        self.resoudre_lieux()  # ville / quartier « Autre » créés ici seulement, formulaire entièrement valide
        utilisateur = User.objects.create_user(
            username=d["email"], email=d["email"], password=d["password1"],
            first_name=d["first_name"].strip(), last_name=d["last_name"].strip(),
        )
        profil = utilisateur.profil  # créé par le signal post_save
        profil.telephone = d["telephone"]
        profil.type_compte = d["type_compte"]
        profil.pays = d["pays_obj"]
        profil.ville = d["ville_obj"]
        profil.quartier = d.get("quartier_obj")
        if d.get("filiere_resolue"):
            genre, valeur = d["filiere_resolue"]
            if genre == "nouvelle":
                # Déduplication par clé insensible : « ASTRONOMIE » et « Astronomie » sont la même filière.
                profil.filiere, _ = trouver_ou_creer(Filiere.objects, valeur)
            else:
                profil.filiere = Filiere.objects.get(pk=valeur)
        profil.save(update_fields=["telephone", "type_compte", "pays", "ville", "quartier", "filiere"])
        return utilisateur


class LieuVisiteurForm(ChampsLieuMixin):
    """Sélecteur pays/ville/quartier du visiteur non connecté (mémorisé dans un cookie).

    Un visiteur sans compte ne crée pas de ville ni de quartier : seules les valeurs
    validées sont proposées, et le pays seul suffit (portée « Mon pays »).
    """

    quartier_facultatif_toujours = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in ("ville", "quartier"):
            self.fields[champ].choices = [c for c in self.fields[champ].choices if c[0] != AUTRE]
            self.fields[champ].help_text = ""
        self.fields["pays"].label = "Votre pays"
        self.fields["ville"].label = "Votre ville (facultatif)"
        self.fields["quartier"].label = "Votre quartier (facultatif)"

    def clean(self):
        data = super().clean()
        if not data.get("ville"):
            self._errors.pop("ville", None)  # pays seul : le visiteur verra « son pays »
            data["ville_obj"], data["quartier_obj"] = None, None
            data["pays_obj"] = Pays.objects.filter(code=data.get("pays") or "").first()
        return data


class ConnexionForm(AuthenticationForm):
    error_messages = {"invalid_login": "E-mail, nom d'utilisateur ou mot de passe incorrect."}
    username = forms.CharField(
        label="E-mail ou nom d'utilisateur",
        widget=forms.TextInput(attrs={**CLASSE, "autofocus": True, "autocomplete": "username"}),
    )
    password = forms.CharField(label="Mot de passe", strip=False, widget=forms.PasswordInput(attrs={**CLASSE, "autocomplete": "current-password"}))

    def clean_username(self):
        identifiant = self.cleaned_data["username"].strip().lower()
        if est_bloque(identifiant):
            raise ValidationError("Trop de tentatives. Réessayez dans 15 minutes.")
        return identifiant


class CodeForm(forms.Form):
    code = forms.CharField(
        label="Code reçu sur WhatsApp", min_length=6, max_length=6,
        widget=forms.TextInput(attrs={**CLASSE, "inputmode": "numeric", "autocomplete": "one-time-code", "placeholder": "000000"}),
    )


class TelephoneForm(forms.Form):
    """Correction du numéro quand le téléphone n'est pas encore confirmé (par exemple après un refus de code)."""

    telephone = forms.CharField(
        label="Nouveau numéro", widget=forms.TextInput(attrs={**CLASSE, "inputmode": "tel", "placeholder": "70 12 34 56"}),
    )

    def clean_telephone(self):
        numero = normaliser_telephone(self.cleaned_data["telephone"])
        if Profil.objects.filter(telephone=numero).exclude(utilisateur=self.utilisateur).exists():
            raise ValidationError("Ce numéro est déjà utilisé par un autre compte.")
        return numero

    def __init__(self, *args, utilisateur=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.utilisateur = utilisateur


class CarteForm(forms.Form):
    carte = forms.ImageField()

    def __init__(self, *args, etudiant=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["carte"].label = (
            "Photo de votre carte d'étudiant (recto)" if etudiant else "Photo de votre pièce d'identité (recto)"
        )

    def clean_carte(self):
        # Ré-encodage JPEG : supprime les métadonnées et garantit un vrai fichier image.
        return preparer_image(self.cleaned_data["carte"], max_cote=1600, fmt="JPEG", nom="carte")


class RefusForm(forms.Form):
    motif = forms.CharField(max_length=200, label="Motif du refus")


class SuspensionForm(forms.Form):
    motif = forms.CharField(max_length=200, label="Motif")


class SignalementForm(forms.ModelForm):
    class Meta:
        model = Signalement
        fields = ["motif", "details"]
        widgets = {
            "motif": forms.RadioSelect,
            "details": forms.Textarea(attrs={**CLASSE, "rows": 4, "placeholder": "Précisions (facultatif)"}),
        }
        labels = {"motif": "Pourquoi signalez-vous ?", "details": "Détails"}
