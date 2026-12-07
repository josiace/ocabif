"""Champs pays / ville / quartier partagés (inscription, annonce, « je cherche »).

Les listes sont filtrées en JavaScript par reconstruction des options (jamais par
`hidden` sur les optgroups) ; sans JavaScript, toutes les options restent visibles et
le serveur valide : la ville doit appartenir au pays, le quartier à la ville.
"""
import json

from django import forms
from django.utils.safestring import mark_safe

from .lieux import capitaliser, trouver, trouver_ou_creer
from .models import Pays, Quartier, Ville

CLASSE = {"class": "champ"}
AUTRE = "autre"


def lieu_de_publication(objet):
    """(code pays, pk ville, pk quartier) d'une annonce ou d'une recherche, ou None."""
    if objet is None or not objet.ville_id:
        return None
    return (objet.pays_id and objet.pays.code, objet.ville_id, objet.quartier_id)


def lieu_de_profil(profil):
    if profil is None or not profil.ville_id:
        return None
    return (profil.pays_id and profil.pays.code, profil.ville_id, profil.quartier_id)


class ChampsLieuMixin(forms.Form):
    """À héberger dans un formulaire qui possède `pays`, `ville`, `quartier`.

    Les objets résolus sont exposés dans cleaned_data : `pays_obj`, `ville_obj`, `quartier_obj`.
    `quartier_facultatif_toujours` = ne jamais exiger le quartier (recherche « je cherche »).
    """

    quartier_facultatif_toujours = False

    pays = forms.ChoiceField(label="Pays", choices=[("", "Choisir…")], widget=forms.Select(attrs=CLASSE))
    ville = forms.ChoiceField(
        label="Ville", choices=[("", "Choisir…")], widget=forms.Select(attrs=CLASSE),
        help_text="Ville absente de la liste ? Choisissez « Autre » : elle sera proposée aux membres suivants après validation.",
    )
    ville_autre = forms.CharField(label="Votre ville", max_length=60, required=False, widget=forms.TextInput(attrs={**CLASSE, "autocomplete": "address-level2"}))
    quartier = forms.ChoiceField(
        label="Quartier", choices=[("", "Choisir…")], required=False, widget=forms.Select(attrs=CLASSE),
        help_text="Demandé si votre ville a des quartiers. Absent de la liste ? Choisissez « Autre ».",
    )
    quartier_autre = forms.CharField(label="Votre quartier", max_length=80, required=False, widget=forms.TextInput(attrs=CLASSE))

    def __init__(self, *args, actuel=None, **kwargs):
        """`actuel` : (pays_code, ville_pk, quartier_pk) valeurs en cours (profil ou annonce)."""
        super().__init__(*args, **kwargs)
        self._construire_listes(actuel)

    # --- listes (validées + valeurs en cours uniquement) ---
    def _villes_visibles(self, actuel_ville_id):
        villes = Ville.objects.filter(validee=True).select_related("pays").order_by("pays__nom", "nom")
        ids = set(villes.values_list("pk", flat=True))
        if actuel_ville_id and actuel_ville_id not in ids:
            extra = list(Ville.objects.filter(pk=actuel_ville_id).select_related("pays"))
            villes = list(villes) + extra
        return villes

    def _quartiers_visibles(self, actuel_quartier_id):
        quartiers = Quartier.objects.filter(validee=True).select_related("ville__pays").order_by("ville__nom", "nom")
        if actuel_quartier_id and not quartiers.filter(pk=actuel_quartier_id).exists():
            quartiers = list(quartiers) + list(Quartier.objects.filter(pk=actuel_quartier_id).select_related("ville__pays"))
        return quartiers

    def _construire_listes(self, actuel):
        actuel_pays, actuel_ville_id, actuel_quartier_id = actuel or ("", None, None)
        self.fields["pays"].choices = [("", "Choisir…")] + [(p.code, p.nom) for p in Pays.objects.all()]

        villes = self._villes_visibles(actuel_ville_id)
        groupes_villes = []
        for pays in Pays.objects.order_by("nom"):
            options = [(str(v.pk), v.nom) for v in villes if v.pays_id == pays.pk]
            if options:
                groupes_villes.append((pays.nom, options))
        self.fields["ville"].choices = [("", "Choisir…")] + groupes_villes + [(AUTRE, "Autre (ajouter…)")]

        quartiers = self._quartiers_visibles(actuel_quartier_id)
        groupes_quartiers = []
        for ville in sorted({q.ville for q in quartiers}, key=lambda v: v.nom):
            options = [(str(q.pk), q.nom) for q in quartiers if q.ville_id == ville.pk]
            groupes_quartiers.append((f"{ville.nom} ({ville.pays.nom})", options))
        self.fields["quartier"].choices = [("", "Choisir…")] + groupes_quartiers + [(AUTRE, "Autre (ajouter…)")]

    def donnees_lieux(self):
        """Arbre pays → villes → quartiers pour le filtre JavaScript (valeurs validées uniquement)."""
        arbres = []
        for pays in Pays.objects.order_by("nom"):
            villes = [
                {
                    "id": v.pk, "nom": v.nom,
                    "quartiers": [{"id": q.pk, "nom": q.nom} for q in v.quartiers.filter(validee=True).order_by("nom")],
                }
                for v in self._villes_visibles(None) if v.pays_id == pays.pk
            ]
            if villes:
                arbres.append({"code": pays.code, "nom": pays.nom, "villes": villes})
        return arbres

    @property
    def donnees_lieux_json(self):
        """L'arbre sérialisé pour le filtre JavaScript (échappé pour une balise <script>)."""
        return mark_safe(json.dumps(self.donnees_lieux(), ensure_ascii=False).replace("<", "\\u003c"))

    # --- validation serveur ---
    def clean(self):
        """Contrôle la saisie sans rien créer : la ville ou le quartier « Autre » n'est
        mémorisé que dans cleaned_data (`ville_saisie` / `quartier_saisie`), la création
        ayant lieu dans save() via `resoudre_lieux()`, une fois le formulaire valide."""
        data = super().clean()
        code_pays, ville_pk, quartier_pk = data.get("pays"), data.get("ville") or "", data.get("quartier") or ""
        if not code_pays:
            self.add_error("pays", "Choisissez votre pays.")
            return data
        pays_obj = Pays.objects.filter(code=code_pays).first()

        ville_obj, quartier_obj = None, None
        if ville_pk == AUTRE:
            saisie = (data.get("ville_autre") or "").strip()
            if not saisie:
                self.add_error("ville_autre", "Indiquez le nom de votre ville.")
            else:
                ville_obj = trouver(Ville.objects, saisie, pays=pays_obj)  # recherche seule, jamais de création
                if ville_obj is None:
                    data["ville_saisie"] = capitaliser(saisie)
        elif ville_pk:
            ville_obj = pays_obj.villes.filter(pk=ville_pk).first() if pays_obj else None
            if ville_obj is None:
                self.add_error("ville", "Cette ville n'appartient pas au pays choisi.")
        else:
            self.add_error("ville", "Choisissez votre ville.")

        if ville_obj is not None:
            if quartier_pk == AUTRE:
                saisie = (data.get("quartier_autre") or "").strip()
                if not saisie:
                    self.add_error("quartier_autre", "Indiquez le nom de votre quartier.")
                else:
                    quartier_obj = trouver(Quartier.objects, saisie, ville=ville_obj)  # recherche seule
                    if quartier_obj is None:
                        data["quartier_saisie"] = capitaliser(saisie)
            elif quartier_pk:
                quartier_obj = ville_obj.quartiers.filter(pk=quartier_pk).first()
                if quartier_obj is None:
                    self.add_error("quartier", "Ce quartier n'appartient pas à la ville choisie.")
            elif not self.quartier_facultatif_toujours and ville_obj.quartiers.exists():
                self.add_error("quartier", "Choisissez votre quartier (ou « Autre »).")
        elif data.get("ville_saisie"):
            if quartier_pk == AUTRE:
                saisie = (data.get("quartier_autre") or "").strip()
                if not saisie:
                    self.add_error("quartier_autre", "Indiquez le nom de votre quartier.")
                else:
                    data["quartier_saisie"] = capitaliser(saisie)
            elif quartier_pk:
                self.add_error("quartier", "Ce quartier n'appartient pas à la ville choisie.")

        data["pays_obj"], data["ville_obj"], data["quartier_obj"] = pays_obj, ville_obj, quartier_obj
        return data

    def resoudre_lieux(self):
        """Crée (sans doublons) la ville et le quartier saisis en « Autre ».

        À appeler dans save(), une fois le formulaire entièrement valide : c'est le seul
        endroit où une saisie « Autre » devient un objet en base.
        """
        data = self.cleaned_data
        ville_obj = data.get("ville_obj")
        if ville_obj is None and data.get("ville_saisie"):
            ville_obj, _cree = trouver_ou_creer(Ville.objects, data.pop("ville_saisie"), pays=data.get("pays_obj"))
            data["ville_obj"] = ville_obj
        if data.get("quartier_saisie"):
            quartier_obj, _cree = trouver_ou_creer(Quartier.objects, data.pop("quartier_saisie"), ville=ville_obj)
            data["quartier_obj"] = quartier_obj
