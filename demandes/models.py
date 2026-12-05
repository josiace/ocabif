from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class DemandeQuerySet(models.QuerySet):
    def actives(self):
        """Recherches en cours : statut actif et non expirées."""
        return self.filter(statut=Demande.ACTIVE, expire_le__gt=timezone.now())

    def complet(self):
        return self.select_related("auteur__profil", "categorie")

    def visibles(self):
        """Recherches visibles : actives et auteurs non masqués (délai dépassé, code refusé, carte refusée, suspension)."""
        from comptes.models import Profil

        return self.actives().exclude(auteur__profil__in=Profil.objects.filter(Profil.q_annonces_masquees()))


class Demande(models.Model):
    """Annonce « Je cherche » : un membre décrit ce qu'il veut acheter, les vendeurs lui proposent leurs objets."""

    ACTIVE, TROUVEE, SUSPENDUE = "active", "trouvee", "suspendue"
    STATUTS = [(ACTIVE, "En cours"), (TROUVEE, "Trouvé"), (SUSPENDUE, "Suspendue")]

    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="demandes")
    categorie = models.ForeignKey("annonces.Categorie", on_delete=models.PROTECT, related_name="demandes")
    titre = models.CharField(max_length=120)
    slug = models.SlugField(max_length=160, blank=True, editable=False)
    description = models.TextField(max_length=1000)
    budget_max = models.PositiveIntegerField("budget maximum (FCFA)", null=True, blank=True, help_text="Facultatif. En francs CFA.")
    # Lieu structuré : pays, ville et quartier (jamais d'adresse exacte ni de GPS).
    pays = models.ForeignKey(
        "comptes.Pays", null=True, blank=True, on_delete=models.PROTECT, related_name="demandes"
    )
    ville = models.ForeignKey(
        "comptes.Ville", null=True, blank=True, on_delete=models.PROTECT, related_name="demandes"
    )
    quartier = models.ForeignKey(
        "comptes.Quartier", null=True, blank=True, on_delete=models.PROTECT, related_name="demandes"
    )
    # Anciennes valeurs en texte libre, conservées pour les recherches non reconnues lors de la migration.
    ville_texte = models.CharField(max_length=60, blank=True, default="")
    lieu = models.CharField("quartier / campus (ancien)", max_length=100, blank=True)
    statut = models.CharField(max_length=10, choices=STATUTS, default=ACTIVE, db_index=True)
    motif_suspension = models.CharField(max_length=20, blank=True)
    vues = models.PositiveIntegerField(default=0)
    date_creation = models.DateTimeField(auto_now_add=True)
    date_modification = models.DateTimeField(auto_now=True)
    expire_le = models.DateTimeField(db_index=True)
    date_trouvee = models.DateTimeField(null=True, blank=True)

    objects = DemandeQuerySet.as_manager()

    class Meta:
        ordering = ["-date_creation"]
        verbose_name = "demande « je cherche »"
        verbose_name_plural = "demandes « je cherche »"
        indexes = [
            models.Index(fields=["statut", "-date_creation"]),
            models.Index(fields=["statut", "quartier"]),
            models.Index(fields=["statut", "ville"]),
            models.Index(fields=["statut", "pays"]),
        ]

    def __str__(self):
        return self.titre

    @staticmethod
    def nouvelle_expiration():
        return timezone.now() + timedelta(days=settings.DEMANDE_DUREE_JOURS)

    def save(self, *args, **kwargs):
        self.slug = slugify(f"{self.titre} {self.ville_libelle}")[:150].strip("-") or "demande"
        if not self.expire_le:
            self.expire_le = self.nouvelle_expiration()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("demandes:detail", kwargs={"slug": self.slug, "pk": self.pk})

    # --- états ---
    @property
    def est_expiree(self):
        return self.statut == self.ACTIVE and self.expire_le <= timezone.now()

    @property
    def est_active(self):
        return self.statut == self.ACTIVE and self.expire_le > timezone.now()

    @property
    def est_trouvee(self):
        return self.statut == self.TROUVEE

    def relancer(self):
        """Remet la recherche en cours pour une nouvelle période."""
        self.statut = self.ACTIVE
        self.date_trouvee = None
        self.expire_le = self.nouvelle_expiration()
        self.save(update_fields=["statut", "date_trouvee", "expire_le", "date_modification", "slug"])

    def marquer_trouvee(self):
        self.statut = self.TROUVEE
        self.date_trouvee = timezone.now()
        self.save(update_fields=["statut", "date_trouvee", "date_modification", "slug"])

    @property
    def auteur_en_verification(self):
        """Auteur au téléphone pas encore confirmé : mention « Vérification en cours », noindex, hors sitemap."""
        return not self.auteur.profil.telephone_verifie

    @property
    def description_courte(self):
        texte = " ".join(self.description.split())
        return texte if len(texte) <= 155 else texte[:152].rstrip() + "…"

    @property
    def budget_txt(self):
        if not self.budget_max:
            return ""
        return f"{self.budget_max:,}".replace(",", " ") + " FCFA"

    # --- lieu affiché ---
    @property
    def ville_libelle(self):
        if self.ville_id:
            return self.ville.nom
        return self.ville_texte

    @property
    def quartier_libelle(self):
        if self.quartier_id:
            return self.quartier.nom
        return self.lieu

    @property
    def lieu_affiche(self):
        """« Quartier, Ville » (jamais d'adresse exacte) ; retombe sur les anciens textes libres."""
        if not self.ville_id and not self.ville_texte:
            return self.quartier_libelle
        return f"{self.quartier_libelle}, {self.ville_libelle}" if self.quartier_libelle else self.ville_libelle

    @property
    def texte_partage(self):
        budget = f" (budget : {self.budget_txt})" if self.budget_max else ""
        return f"Je cherche : {self.titre}{budget} à {self.ville_libelle}. Vous l'avez ? Proposez-le sur Ocabif."


class Proposition(models.Model):
    """Un vendeur propose une de ses annonces en réponse à une recherche."""

    demande = models.ForeignKey(Demande, on_delete=models.CASCADE, related_name="propositions")
    annonce = models.ForeignKey("annonces.Annonce", on_delete=models.CASCADE, related_name="propositions")
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["demande", "annonce"], name="une_proposition_par_annonce_et_demande")]

    def __str__(self):
        return f"{self.annonce} → {self.demande}"


def demandes_pour_annonce(annonce, limite=3):
    """Recherches en cours qui pourraient correspondre à une annonce : même catégorie, classées par mots communs."""
    mots = {m for m in slugify(annonce.titre).split("-") if len(m) > 3}
    candidates = (
        Demande.objects.visibles().complet().filter(categorie=annonce.categorie)
        .exclude(auteur=annonce.vendeur).exclude(propositions__annonce=annonce)
    )[:30]

    def score(demande):
        return len(mots & {m for m in slugify(demande.titre).split("-") if len(m) > 3})

    return sorted(candidates, key=lambda d: (-score(d), -d.date_creation.timestamp()))[:limite]
