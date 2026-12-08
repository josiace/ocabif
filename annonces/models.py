from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class Categorie(models.Model):
    nom = models.CharField(max_length=80)
    slug = models.SlugField(max_length=90, unique=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="enfants"
    )
    description_seo = models.CharField(
        "meta description", max_length=160, blank=True,
        help_text="Texte affiché dans Google sous le titre (≈155 caractères).",
    )
    intro_seo = models.TextField(
        "texte d'introduction", blank=True,
        help_text="Court paragraphe unique affiché en haut de la page de catégorie (SEO).",
    )
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "nom"]
        verbose_name = "catégorie"

    def __str__(self):
        return f"{self.parent.nom} › {self.nom}" if self.parent_id else self.nom

    def get_absolute_url(self):
        return reverse("annonces:categorie", kwargs={"slug": self.slug})

    def ids_avec_enfants(self):
        ids = [self.pk]
        ids += list(Categorie.objects.filter(parent=self).values_list("pk", flat=True))
        return ids


class AnnonceQuerySet(models.QuerySet):
    def publiees(self):
        """Annonces en ligne et visibles : celles des comptes au téléphone non confirmé au-delà du délai,
        au téléphone refusé, à la carte refusée ou suspendus sont masquées (filtre en requête, sans cron)."""
        from comptes.models import Profil

        return self.filter(statut=self.model.PUBLIEE).exclude(
            vendeur__profil__in=Profil.objects.filter(Profil.q_annonces_masquees())
        )

    def publiques(self):
        """Annonces consultables par tous (en ligne ou vendues)."""
        return self.filter(statut__in=[Annonce.PUBLIEE, Annonce.VENDUE])

    def complet(self):
        return self.select_related("vendeur__profil", "categorie").prefetch_related("photos")


class Annonce(models.Model):
    BROUILLON, PUBLIEE, VENDUE, SUSPENDUE = "brouillon", "publiee", "vendue", "suspendue"
    STATUTS = [
        (BROUILLON, "Brouillon"),
        (PUBLIEE, "En ligne"),
        (VENDUE, "Vendue"),
        (SUSPENDUE, "Suspendue"),
    ]
    ETATS = [
        ("neuf", "Neuf"),
        ("tres_bon", "Très bon état"),
        ("bon", "Bon état"),
        ("usage", "Usé / à réparer"),
    ]
    VENTE, DON, LOCATION, ECHANGE = "vente", "don", "location", "echange"
    TYPES = [
        (VENTE, "À vendre"),
        (DON, "Don"),
        (LOCATION, "Location"),
        (ECHANGE, "Échange"),
    ]

    vendeur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="annonces"
    )
    categorie = models.ForeignKey(Categorie, on_delete=models.PROTECT, related_name="annonces")
    titre = models.CharField(max_length=120)
    slug = models.SlugField(max_length=160, blank=True, editable=False)
    description = models.TextField(max_length=5000)
    type_publication = models.CharField("type de publication", max_length=10, choices=TYPES, default="vente", db_index=True)
    prix = models.PositiveIntegerField("prix (FCFA)", help_text="En francs CFA. 0 = gratuit.")
    negociable = models.BooleanField("prix négociable", default=False)
    etat = models.CharField("état", max_length=10, choices=ETATS, default="bon")
    # Lieu structuré : pays, ville et quartier liés aux listes (jamais d'adresse exacte ni de GPS).
    pays = models.ForeignKey(
        "comptes.Pays", null=True, blank=True, on_delete=models.PROTECT, related_name="annonces"
    )
    ville = models.ForeignKey(
        "comptes.Ville", null=True, blank=True, on_delete=models.PROTECT, related_name="annonces"
    )
    quartier = models.ForeignKey(
        "comptes.Quartier", null=True, blank=True, on_delete=models.PROTECT, related_name="annonces"
    )
    # Anciennes valeurs en texte libre, conservées pour les annonces dont la ville/quartier
    # n'ont pas été reconnues lors de la migration (voir la commande lieux_non_reconnus).
    ville_texte = models.CharField(max_length=60, blank=True, default="")
    lieu = models.CharField("quartier / campus (ancien)", max_length=100, blank=True)
    statut = models.CharField(max_length=12, choices=STATUTS, default=BROUILLON, db_index=True)
    motif_suspension = models.CharField(max_length=20, blank=True)
    vues = models.PositiveIntegerField(default=0)
    date_creation = models.DateTimeField(auto_now_add=True)
    date_modification = models.DateTimeField(auto_now=True)
    date_publication = models.DateTimeField(null=True, blank=True)
    date_vente = models.DateTimeField(null=True, blank=True)

    objects = AnnonceQuerySet.as_manager()

    class Meta:
        ordering = ["-date_publication", "-date_creation"]
        indexes = [
            models.Index(fields=["statut", "-date_publication"]),
            models.Index(fields=["statut", "quartier"]),
            models.Index(fields=["statut", "ville"]),
            models.Index(fields=["statut", "pays"]),
        ]

    def __str__(self):
        return self.titre

    def save(self, *args, **kwargs):
        self.slug = slugify(f"{self.titre} {self.ville_libelle}")[:150].strip("-") or "annonce"
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("annonces:detail", kwargs={"slug": self.slug, "pk": self.pk})

    # --- états ---
    @property
    def est_publiee(self):
        return self.statut == self.PUBLIEE

    @property
    def est_vendue(self):
        return self.statut == self.VENDUE

    @property
    def vendeur_en_verification(self):
        """Vendeur au téléphone pas encore confirmé : mention « Vérification en cours », noindex, hors sitemap."""
        return not self.vendeur.profil.telephone_verifie

    def publier(self):
        self.statut = self.PUBLIEE
        self.motif_suspension = ""
        if not self.date_publication:
            self.date_publication = timezone.now()
        self.save(update_fields=["statut", "motif_suspension", "date_publication", "date_modification", "slug"])

    @property
    def couverture(self):
        photos = list(self.photos.all())
        return photos[0] if photos else None

    @property
    def description_courte(self):
        texte = " ".join(self.description.split())
        return texte if len(texte) <= 155 else texte[:152].rstrip() + "…"

    # --- lieu affiché ---
    @property
    def ville_libelle(self):
        """Nom de la ville liée, ou l'ancien texte libre si la ville n'a pas été reconnue."""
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
        prix = "gratuit" if self.prix == 0 else f"{self.prix:,}".replace(",", " ") + " FCFA"
        return f"{self.titre} — {prix} à {self.ville_libelle}. À voir sur Ocabif :"


class PhotoAnnonce(models.Model):
    annonce = models.ForeignKey(Annonce, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="annonces/%Y/%m/")
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "id"]

    def __str__(self):
        return f"Photo {self.ordre} de « {self.annonce.titre} »"

    @property
    def alt(self):
        return f"{self.annonce.titre} — photo {self.ordre + 1}"


@receiver(post_delete, sender=PhotoAnnonce)
def supprimer_fichier_photo(sender, instance, **kwargs):
    if instance.image:
        instance.image.delete(save=False)
