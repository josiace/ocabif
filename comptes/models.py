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

    utilisateur = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profil")
    telephone = models.CharField(max_length=20, blank=True)
    telephone_verifie = models.BooleanField(default=False)
    faculte = models.CharField("faculté / établissement", max_length=20, choices=FACULTES, blank=True)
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
        """Publier, contacter, noter : compte vérifié et non suspendu."""
        return self.est_verifie and not self.suspendu

    # --- affichage public (protège l'identité complète) ---
    @property
    def nom_public(self):
        u = self.utilisateur
        prenom = u.first_name.strip() or "Membre"
        initiale = f" {u.last_name.strip()[0].upper()}." if u.last_name.strip() else ""
        return f"{prenom}{initiale}"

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
    """Code à 6 chiffres ; empreinte pour vérifier, chiffrement temporaire pour l’équipe."""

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
        profil.save(update_fields=["telephone_verifie"])
        return True

    def refuser(self, par):
        self.statut, self.traite_le, self.traite_par = self.REFUSEE, timezone.now(), par
        self.save(update_fields=["statut", "traite_le", "traite_par"])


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
