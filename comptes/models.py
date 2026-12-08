import secrets
import base64
import hashlib
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage, Storage, storages
from django.db import models
from django.db.models import Q
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from django.utils.deconstruct import deconstructible
from django.utils.crypto import constant_time_compare, salted_hmac
from urllib.parse import quote

User = get_user_model()

FACULTES = [
    ("FMOS", "Médecine — FMOS (Faculté de Médecine et d'Odonto-Stomatologie)"),
    ("FAPH", "Pharmacie — FAPH (Faculté de Pharmacie)"),
    ("FST", "Sciences et Techniques — FST"),
    ("FSEG", "Économie et Gestion — FSEG (Faculté des Sciences Économiques et de Gestion)"),
    ("DROIT", "Droit et Sciences politiques"),
    ("LETTRES", "Lettres, Langues et Sciences humaines"),
    ("INGENIEUR", "École d'ingénieurs / Informatique"),
    ("GESTION", "Institut de gestion / Commerce"),
    ("AUTRE", "Autre établissement"),
]


class Pays(models.Model):
    """Pays des étudiants : liste de départ, enrichie par l'administration."""

    code = models.CharField("code ISO", max_length=2, unique=True)
    nom = models.CharField(max_length=60, unique=True)
    devise = models.CharField("devise (ISO 4217)", max_length=3, default="XOF")

    class Meta:
        ordering = ["nom"]
        verbose_name = "pays"
        verbose_name_plural = "pays"

    def __str__(self):
        return self.nom


class Ville(models.Model):
    """Villes proposées à l'inscription : celles entrées manuellement deviennent choisirables par tous."""

    pays = models.ForeignKey(Pays, on_delete=models.PROTECT, related_name="villes")
    nom = models.CharField(max_length=60)
    validee = models.BooleanField(
        "validée", default=False, db_index=True,
        help_text="Les villes préremplies sont validées. Une ville ajoutée via « Autre » n'est visible des autres "
                  "membres qu'après validation par l'équipe (le membre qui l'a choisie la garde).",
    )

    class Meta:
        ordering = ["nom"]
        constraints = [models.UniqueConstraint(fields=["pays", "nom"], name="ville_unique_par_pays")]
        verbose_name = "ville"
        verbose_name_plural = "villes"

    def __str__(self):
        return f"{self.nom} ({self.pays.nom})"


class Quartier(models.Model):
    """Quartiers d'une ville : préremplis pour Bamako, enrichis via « Autre » après validation."""

    ville = models.ForeignKey(Ville, on_delete=models.PROTECT, related_name="quartiers")
    nom = models.CharField(max_length=80)
    validee = models.BooleanField(
        "validé", default=False, db_index=True,
        help_text="Les quartiers préremplis sont validés. Un quartier ajouté via « Autre » n'est visible des "
                  "autres membres qu'après validation par l'équipe.",
    )

    class Meta:
        ordering = ["nom"]
        constraints = [models.UniqueConstraint(fields=["ville", "nom"], name="quartier_unique_par_ville")]
        verbose_name = "quartier"
        verbose_name_plural = "quartiers"

    def __str__(self):
        return f"{self.nom} ({self.ville.nom})"


class Filiere(models.Model):
    """Filières / établissements : liste de départ, enrichie par les inscriptions « Autre »."""

    nom = models.CharField(max_length=80, unique=True)
    validee = models.BooleanField(
        "validée", default=False, db_index=True,
        help_text="Les filières préremplies sont validées. Une filière ajoutée via « Autre » n'est visible des "
                  "autres membres qu'après validation par l'équipe.",
    )

    class Meta:
        ordering = ["nom"]
        verbose_name = "filière / établissement"
        verbose_name_plural = "filières / établissements"

    def __str__(self):
        return self.nom


@deconstructible
class StockagePrive(Storage):
    """Cartes d'étudiant : jamais accessibles par une URL publique."""

    @property
    def _cible(self):
        if "prive" in settings.STORAGES:
            return storages["prive"]
        return FileSystemStorage(location=settings.PRIVATE_ROOT, base_url="/interdit/")

    def _open(self, name, mode="rb"):
        return self._cible.open(name, mode)

    def _save(self, name, content):
        return self._cible.save(name, content)

    def delete(self, name):
        self._cible.delete(name)

    def exists(self, name):
        return self._cible.exists(name)

    def size(self, name):
        return self._cible.size(name)

    def path(self, name):
        return self._cible.path(name)

    def url(self, name):
        return f"/interdit/{name}"


def chemin_carte(instance, nom_fichier):
    return f"cartes/{instance.utilisateur_id}/{secrets.token_hex(8)}.jpg"


class Profil(models.Model):
    INCOMPLET, EN_ATTENTE, VERIFIE, REFUSE = "incomplet", "en_attente", "verifie", "refuse"
    STATUTS = [
        (INCOMPLET, "Carte non envoyée"),
        (EN_ATTENTE, "En attente de validation"),
        (VERIFIE, "Vérifié"),
        (REFUSE, "Refusé"),
    ]
    ETUDIANT, PARTICULIER = "etudiant", "particulier"
    TYPES_COMPTE = [(ETUDIANT, "Étudiant"), (PARTICULIER, "Particulier")]

    utilisateur = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profil")
    type_compte = models.CharField(
        "type de compte", max_length=12, choices=TYPES_COMPTE, default=ETUDIANT, db_index=True,
        help_text="Choisi à l'inscription. Les comptes créés avant l'ouverture restent Étudiant.",
    )
    telephone = models.CharField(max_length=20, blank=True)
    telephone_verifie = models.BooleanField(default=False)
    telephone_refuse = models.BooleanField(
        "téléphone refusé", default=False,
        help_text="L'équipe a refusé le dernier code : annonces masquées jusqu'à la confirmation d'un numéro corrigé.",
    )
    motif_refus_telephone = models.CharField("motif du refus du téléphone", max_length=200, blank=True, default="")
    publications_sans_carte = models.PositiveSmallIntegerField(
        "publications sans carte (ancien compteur)", default=0,
        help_text="Ancien compteur cumulé, remplacé par la limite d'annonces actives sans pièce vérifiée. Conservé pour l'historique.",
    )
    faculte = models.CharField("faculté / établissement (ancien)", max_length=20, choices=FACULTES, blank=True)
    pays = models.ForeignKey(Pays, null=True, blank=True, on_delete=models.PROTECT, related_name="profils")
    ville = models.ForeignKey(Ville, null=True, blank=True, on_delete=models.PROTECT, related_name="profils")
    quartier = models.ForeignKey(Quartier, null=True, blank=True, on_delete=models.PROTECT, related_name="profils")
    filiere = models.ForeignKey(Filiere, null=True, blank=True, on_delete=models.PROTECT, related_name="profils")
    statut_verification = models.CharField(max_length=12, choices=STATUTS, default=INCOMPLET, db_index=True)
    type_verification = models.CharField(max_length=20, default="etudiant")
    carte = models.FileField(upload_to=chemin_carte, storage=StockagePrive(), null=True, blank=True)
    motif_refus = models.CharField(max_length=200, blank=True)
    date_soumission = models.DateTimeField(null=True, blank=True)
    date_validation = models.DateTimeField(null=True, blank=True)
    suspendu = models.BooleanField(default=False)
    motif_suspension = models.CharField(max_length=200, blank=True)
    date_suspension = models.DateTimeField(null=True, blank=True)
    avertissements = models.PositiveSmallIntegerField(default=0)
    date_inscription = models.DateTimeField(auto_now_add=True)
    # Attribution (mesure d'audience) : utm mémorisés 30 jours dans un cookie interne,
    # rattachés ici à l'inscription. Valeurs nettoyées, sans donnée personnelle.
    source_inscription = models.CharField("source d'inscription", max_length=60, blank=True, default="")
    contenu_inscription = models.CharField("contenu (utm_content)", max_length=60, blank=True, default="")
    campagne_inscription = models.CharField("campagne (utm_campaign)", max_length=100, blank=True, default="")
    date_confirmation_telephone = models.DateTimeField(
        "date de confirmation du téléphone", null=True, blank=True,
        help_text="Renseignée à toute confirmation du téléphone (message, code de secours, administration).",
    )

    class Meta:
        verbose_name = "profil"
        constraints = [
            models.UniqueConstraint(
                fields=["telephone"], condition=~Q(telephone=""), name="telephone_unique_si_renseigne"
            )
        ]

    def __str__(self):
        return f"Profil de {self.utilisateur.get_username()}"

    # --- droits ---
    @property
    def est_verifie(self):
        return self.statut_verification == self.VERIFIE and self.telephone_verifie

    @property
    def peut_agir(self):
        """Publier, contacter, noter : téléphone confirmé (ou vérification complète) et non suspendu."""
        return (self.telephone_verifie or self.est_verifie) and not self.suspendu

    # --- vérification provisoire (téléphone pas encore confirmé) ---
    @property
    def en_verification_provisoire(self):
        """Pendant VERIF_PROVISOIRE_H après l'inscription : téléphone non confirmé, non refusé, non suspendu."""
        return (
            not self.telephone_verifie
            and not self.telephone_refuse
            and not self.suspendu
            and timezone.now() < self.date_inscription + timedelta(hours=settings.VERIF_PROVISOIRE_H)
        )

    @property
    def verif_provisoire_expiree(self):
        """Délai provisoire écoulé sans confirmation du téléphone : les annonces sont masquées."""
        return (
            not self.telephone_verifie
            and not self.telephone_refuse
            and not self.suspendu
            and timezone.now() >= self.date_inscription + timedelta(hours=settings.VERIF_PROVISOIRE_H)
        )

    @property
    def carte_envoyee(self):
        """Carte envoyée, en attente ou validée."""
        return self.statut_verification in (self.EN_ATTENTE, self.VERIFIE)

    # --- droits détaillés ---
    @property
    def peut_publier(self):
        if self.suspendu or self.telephone_refuse:
            return False
        if not self.telephone_verifie and not self.en_verification_provisoire:
            return False
        if self.statut_verification == self.REFUSE:
            return False  # carte refusée : annonces masquées jusqu'au renvoi
        if self.carte_envoyee:
            return True
        # Sans pièce vérifiée : nombre maximum d'annonces actives (en ligne), réglable.
        return self.annonces_actives < settings.ANNONCES_SANS_CARTE_MAX

    @property
    def annonces_actives(self):
        """Annonces actuellement en ligne (le quota sans pièce vérifiée porte sur ce nombre)."""
        from annonces.models import Annonce

        return self.utilisateur.annonces.filter(statut=Annonce.PUBLIEE).count()

    @property
    def peut_ecrire(self):
        """Répondre dans une conversation existante."""
        return not self.suspendu and (self.telephone_verifie or self.en_verification_provisoire)

    @property
    def peut_demarrer(self):
        """Démarrer une conversation : téléphone confirmé (la carte n'est pas exigée)."""
        return not self.suspendu and self.telephone_verifie

    @property
    def peut_noter(self):
        """Noter une vente : téléphone confirmé."""
        return not self.suspendu and self.telephone_verifie

    # --- visibilité publique des annonces ---
    @property
    def annonces_masquees(self):
        if self.suspendu:
            return True
        if not self.telephone_verifie:
            return self.telephone_refuse or self.verif_provisoire_expiree
        return self.statut_verification == self.REFUSE

    @classmethod
    def q_annonces_masquees(cls):
        """Filtre Q des profils dont les annonces doivent être masquées (à appliquer aux requêtes, sans cron)."""
        echeance = timezone.now() - timedelta(hours=settings.VERIF_PROVISOIRE_H)
        return (
            Q(suspendu=True)
            | Q(telephone_refuse=True)
            | Q(telephone_verifie=False, date_inscription__lt=echeance)
            | Q(telephone_verifie=True, statut_verification=cls.REFUSE)
        )

    # --- affichage public (protège l'identité complète) ---
    @property
    def badge_verification(self):
        """Badge selon le type de compte : « Étudiant vérifié » ou « Identité vérifiée »."""
        return "Étudiant vérifié" if self.type_compte == self.ETUDIANT else "Identité vérifiée"

    @property
    def nom_public(self):
        u = self.utilisateur
        prenom = u.first_name.strip() or "Membre"
        initiale = f" {u.last_name.strip()[0].upper()}." if u.last_name.strip() else ""
        return f"{prenom}{initiale}"

    @property
    def filiere_affichee(self):
        """Filière actuelle, ou l'ancienne faculté pour les comptes d'avant l'international."""
        if self.filiere_id:
            return self.filiere.nom
        return self.get_faculte_display() if self.faculte else ""

    @property
    def lieu_affiche(self):
        """« Ville, Pays » du profil, ou juste le pays si la ville est inconnue."""
        if self.ville_id:
            return f"{self.ville.nom}, {self.ville.pays.nom}"
        if self.pays_id:
            return self.pays.nom
        return ""

    def supprimer_carte(self):
        """La photo n'est gardée que le temps de la validation."""
        if self.carte:
            self.carte.delete(save=False)
        self.carte = None


@receiver(post_save, sender=User)
def creer_profil(sender, instance, created, **kwargs):
    if created:
        Profil.objects.get_or_create(utilisateur=instance)


class CodeVerification(models.Model):
    """Code à 6 chiffres ; empreinte pour vérifier, chiffrement temporaire pour l'équipe."""

    utilisateur = models.ForeignKey(User, on_delete=models.CASCADE, related_name="codes_verification")
    code_hash = models.CharField(max_length=64)
    code_chiffre = models.TextField(blank=True, default="", editable=False)
    cree_le = models.DateTimeField(auto_now_add=True)
    expire_le = models.DateTimeField()
    tentatives = models.PositiveSmallIntegerField(default=0)
    utilise = models.BooleanField(default=False)

    @staticmethod
    def _hash(utilisateur, code):
        return salted_hmac("ocabif.code_tel", f"{utilisateur.pk}:{code}").hexdigest()

    @classmethod
    def emettre(cls, utilisateur):
        """Crée un code. Renvoie None si trop de demandes (anti-abus)."""
        maintenant = timezone.now()
        # Nettoie les empreintes chiffrées des codes arrivés à expiration.
        cls.objects.filter(utilise=False, expire_le__lte=maintenant).update(utilise=True, code_chiffre="")
        recents = cls.objects.filter(utilisateur=utilisateur, cree_le__gt=maintenant - timedelta(hours=1))
        if recents.count() >= settings.CODE_TEL_MAX_PAR_HEURE:
            return None
        if recents.filter(cree_le__gt=maintenant - timedelta(seconds=settings.CODE_TEL_DELAI_RENVOI_S)).exists():
            return None
        code = f"{secrets.randbelow(10**6):06d}"
        cls.objects.filter(utilisateur=utilisateur, utilise=False).update(utilise=True, code_chiffre="")
        cls.objects.create(
            utilisateur=utilisateur,
            code_hash=cls._hash(utilisateur, code),
            code_chiffre=cls._chiffrer(code),
            expire_le=maintenant + timedelta(minutes=settings.CODE_TEL_VALIDITE_MIN),
        )
        return code

    @staticmethod
    def _fernet():
        """Clé de chiffrement dérivée du SECRET_KEY ; aucune clé supplémentaire à configurer."""
        from cryptography.fernet import Fernet

        cle = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(cle))

    @classmethod
    def _chiffrer(cls, code):
        return cls._fernet().encrypt(code.encode("ascii")).decode("ascii")

    def lire_code_pour_equipe(self):
        """Déchiffre le code temporaire. À appeler exclusivement depuis une vue réservée au staff."""
        if self.utilise or self.expire_le <= timezone.now() or not self.code_chiffre:
            return ""
        try:
            return self._fernet().decrypt(self.code_chiffre.encode("ascii")).decode("ascii")
        except Exception:
            return ""

    @classmethod
    def verifier(cls, utilisateur, code):
        entree = (
            cls.objects.filter(utilisateur=utilisateur, utilise=False, expire_le__gt=timezone.now())
            .order_by("-cree_le")
            .first()
        )
        if not entree:
            return False
        entree.tentatives += 1
        if entree.tentatives > settings.CODE_TEL_MAX_TENTATIVES:
            entree.utilise = True
            entree.code_chiffre = ""
            entree.save(update_fields=["tentatives", "utilise", "code_chiffre"])
            return False
        bon = constant_time_compare(entree.code_hash, cls._hash(utilisateur, (code or "").strip()))
        if bon:
            entree.utilise = True
            entree.code_chiffre = ""
        entree.save(update_fields=["tentatives", "utilise", "code_chiffre"])
        return bon


class CanalVerification(models.Model):
    """Numéro (WhatsApp ou SMS) auquel un membre envoie son code pour prouver qu'il possède son téléphone.

    Modifiable dans l'administration : changer de numéro ne demande aucun changement de code.
    """

    WHATSAPP, SMS = "whatsapp", "sms"
    TYPES = [(WHATSAPP, "WhatsApp"), (SMS, "SMS")]
    OPERATEURS = [("orange", "Orange"), ("malitel", "Malitel"), ("autre", "Autre")]

    type = models.CharField(max_length=10, choices=TYPES)
    operateur = models.CharField("opérateur", max_length=10, choices=OPERATEURS)
    numero = models.CharField("numéro", max_length=20, help_text="Numéro qui reçoit les messages. Ex. 70 12 34 56 ou +223 70 12 34 56")
    actif = models.BooleanField(default=True, help_text="Décochez pour retirer ce numéro du site sans le supprimer.")
    ordre = models.PositiveSmallIntegerField(default=0, help_text="Plus petit = affiché en premier.")

    class Meta:
        ordering = ["ordre", "type", "operateur"]
        verbose_name = "numéro de vérification"
        verbose_name_plural = "numéros de vérification"

    def clean(self):
        from .phone import normaliser_telephone

        self.numero = normaliser_telephone(self.numero)

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.libelle} — {self.numero}"

    @property
    def libelle(self):
        return f"{self.get_type_display()} {self.get_operateur_display()}"

    @property
    def numero_affiche(self):
        n = self.numero
        if n.startswith("+223") and len(n) == 12:
            return f"+223 {n[4:6]} {n[6:8]} {n[8:10]} {n[10:12]}"
        return n

    def lien(self, message):
        """Lien qui ouvre WhatsApp (ou l'application SMS) avec le message déjà écrit."""
        if self.type == self.WHATSAPP:
            return f"https://wa.me/{self.numero.lstrip('+')}?text={quote(message)}"
        return f"sms:{self.numero}?&body={quote(message)}"  # « ?& » : compatible Android et iPhone


class DemandeVerification(models.Model):
    """Un membre a reçu un code à envoyer par message ; l'équipe confirme en voyant le message arriver."""

    EN_ATTENTE, CONFIRMEE, REFUSEE = "en_attente", "confirmee", "refusee"
    STATUTS = [(EN_ATTENTE, "En attente"), (CONFIRMEE, "Confirmée"), (REFUSEE, "Refusée")]

    utilisateur = models.ForeignKey(User, on_delete=models.CASCADE, related_name="demandes_verification")
    code = models.CharField(max_length=12, db_index=True)
    telephone = models.CharField(max_length=20, help_text="Numéro du profil au moment de la demande : le message doit venir de ce numéro.")
    statut = models.CharField(max_length=10, choices=STATUTS, default=EN_ATTENTE, db_index=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    expire_le = models.DateTimeField()
    traite_le = models.DateTimeField(null=True, blank=True)
    traite_par = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "demande de vérification par message"
        verbose_name_plural = "demandes de vérification par message"

    def __str__(self):
        return f"{self.code} — {self.telephone}"

    @property
    def message(self):
        return f"Ocabif : je confirme mon numéro. Code {self.code}"

    @property
    def est_valide(self):
        return self.statut == self.EN_ATTENTE and self.expire_le > timezone.now()

    @classmethod
    def en_cours(cls, utilisateur):
        return cls.objects.filter(utilisateur=utilisateur, statut=cls.EN_ATTENTE, expire_le__gt=timezone.now()).first()

    @classmethod
    def emettre(cls, utilisateur):
        """Renvoie la demande en cours, ou en crée une. None si trop de demandes aujourd'hui (anti-abus)."""
        existante = cls.en_cours(utilisateur)
        if existante:
            return existante
        maintenant = timezone.now()
        if cls.objects.filter(utilisateur=utilisateur, cree_le__gt=maintenant - timedelta(days=1)).count() >= settings.VERIF_MESSAGE_MAX_PAR_JOUR:
            return None
        return cls.objects.create(
            utilisateur=utilisateur, telephone=utilisateur.profil.telephone,
            code=f"OCA-{secrets.randbelow(10**6):06d}",
            expire_le=maintenant + timedelta(hours=settings.VERIF_MESSAGE_VALIDITE_H),
        )

    def confirmer(self, par):
        """Marque le téléphone comme vérifié (si le numéro du profil n'a pas changé entre-temps)."""
        profil = self.utilisateur.profil
        if profil.telephone != self.telephone:
            return False
        self.statut, self.traite_le, self.traite_par = self.CONFIRMEE, timezone.now(), par
        self.save(update_fields=["statut", "traite_le", "traite_par"])
        profil.telephone_verifie = True
        profil.telephone_refuse = False
        profil.motif_refus_telephone = ""
        if profil.date_confirmation_telephone is None:
            profil.date_confirmation_telephone = self.traite_le
        profil.save(update_fields=["telephone_verifie", "telephone_refuse", "motif_refus_telephone", "date_confirmation_telephone"])
        # Toute confirmation clôture les autres demandes et codes en attente du membre :
        # plus rien à traiter pour l'équipe, aucun risque de refus sur un profil confirmé.
        DemandeVerification.objects.filter(utilisateur=self.utilisateur, statut=self.EN_ATTENTE).exclude(pk=self.pk).update(
            statut=self.REFUSEE, traite_le=timezone.now(), traite_par=par
        )
        CodeVerification.objects.filter(utilisateur=self.utilisateur, utilise=False).update(utilise=True, code_chiffre="")
        return True

    def refuser(self, par):
        self.statut, self.traite_le, self.traite_par = self.REFUSEE, timezone.now(), par
        self.save(update_fields=["statut", "traite_le", "traite_par"])


class VisiteJour(models.Model):
    """Visites uniques (une par session et par jour), agrégées par source.

    Aucune IP, aucun identifiant : un compteur par jour et par source, et rien d'autre.
    """

    jour = models.DateField(default=timezone.localdate, db_index=True)
    source = models.CharField("source", max_length=60, db_index=True)
    total = models.PositiveIntegerField("visites", default=0)

    class Meta:
        ordering = ["-jour", "-total"]
        verbose_name = "visites d'un jour (source)"
        verbose_name_plural = "visites d'un jour (source)"
        constraints = [
            models.UniqueConstraint(fields=["jour", "source"], name="visite_unique_par_jour_et_source")
        ]

    def __str__(self):
        return f"{self.jour} — {self.source} : {self.total}"

    @classmethod
    def compter(cls, jour_iso, source, maximum=200):
        """Incrémente le compteur du jour pour la source ; crée la ligne si besoin.

        Garde-fou anti-abus : au-delà du maximum de sources distinctes dans la journée,
        les nouvelles sources ne sont pas comptées.
        """
        existante = cls.objects.filter(jour=jour_iso, source=source).first()
        if existante:
            cls.objects.filter(pk=existante.pk).update(total=models.F("total") + 1)
            return
        if cls.objects.filter(jour=jour_iso).count() >= maximum:
            return
        cls.objects.create(jour=jour_iso, source=source, total=1)


class EvenementGrowth(models.Model):
    """Conversion à envoyer à Growth Copilot (file en base : jamais d'appel bloquant)."""

    EN_ATTENTE, ENVOYE, ECHEC = "en_attente", "envoye", "echec"
    STATUTS = [(EN_ATTENTE, "En attente"), (ENVOYE, "Envoyé"), (ECHEC, "Échec")]

    kind = models.CharField("type d'événement", max_length=20)
    event_id = models.CharField("identifiant d'événement", max_length=40, unique=True)
    code = models.CharField("code de campagne (utm_content)", max_length=60, blank=True, default="")
    utilisateur = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="evenements_growth")
    statut = models.CharField(max_length=10, choices=STATUTS, default=EN_ATTENTE, db_index=True)
    tentatives = models.PositiveSmallIntegerField(default=0)
    derniere_erreur = models.CharField("dernière erreur", max_length=200, blank=True, default="")
    prochaine_tentative = models.DateTimeField(null=True, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    envoye_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "événement Growth Copilot"
        verbose_name_plural = "événements Growth Copilot"

    def __str__(self):
        return f"{self.kind} — {self.event_id[:8]} ({self.get_statut_display()})"


class Signalement(models.Model):
    MOTIFS = [
        ("arnaque", "Arnaque ou fraude"),
        ("interdit", "Objet interdit"),
        ("faux", "Fausse annonce ou photos trompeuses"),
        ("harcelement", "Harcèlement ou insultes"),
        ("spam", "Spam ou publicité"),
        ("autre", "Autre"),
    ]
    NOUVEAU, TRAITE, REJETE = "nouveau", "traite", "rejete"
    STATUTS = [(NOUVEAU, "Nouveau"), (TRAITE, "Traité"), (REJETE, "Rejeté")]

    auteur = models.ForeignKey(User, on_delete=models.CASCADE, related_name="signalements_faits")
    annonce = models.ForeignKey("annonces.Annonce", null=True, blank=True, on_delete=models.CASCADE, related_name="signalements")
    utilisateur = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, related_name="signalements_recus")
    avis = models.ForeignKey("avis.Avis", null=True, blank=True, on_delete=models.CASCADE, related_name="signalements")
    demande = models.ForeignKey("demandes.Demande", null=True, blank=True, on_delete=models.CASCADE, related_name="signalements")
    motif = models.CharField(max_length=15, choices=MOTIFS)
    details = models.TextField(max_length=1000, blank=True)
    statut = models.CharField(max_length=10, choices=STATUTS, default=NOUVEAU, db_index=True)
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_creation"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(annonce__isnull=False, utilisateur__isnull=True, avis__isnull=True, demande__isnull=True)
                    | Q(annonce__isnull=True, utilisateur__isnull=False, avis__isnull=True, demande__isnull=True)
                    | Q(annonce__isnull=True, utilisateur__isnull=True, avis__isnull=False, demande__isnull=True)
                    | Q(annonce__isnull=True, utilisateur__isnull=True, avis__isnull=True, demande__isnull=False)
                ),
                name="signalement_une_seule_cible",
            )
        ]

    @property
    def cible(self):
        return self.annonce or self.utilisateur or self.avis or self.demande

    @property
    def type_cible(self):
        if self.annonce_id:
            return "annonce"
        if self.utilisateur_id:
            return "membre"
        if self.demande_id:
            return "recherche"
        return "avis"

    def __str__(self):
        return f"Signalement #{self.pk} ({self.get_motif_display()})"
