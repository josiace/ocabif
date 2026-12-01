from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Vente(models.Model):
    """Vente confirmée par le vendeur : c'est elle qui autorise les avis."""

    annonce = models.ForeignKey("annonces.Annonce", on_delete=models.CASCADE, related_name="ventes")
    vendeur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ventes")
    acheteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="achats")
    date = models.DateTimeField(default=timezone.now)
    annulee = models.BooleanField(default=False)
    date_annulation = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(
                fields=["annonce"], condition=Q(annulee=False), name="une_seule_vente_active_par_annonce"
            )
        ]

    def __str__(self):
        return f"Vente #{self.pk} — {self.annonce.titre}"

    def participants(self):
        return (self.vendeur, self.acheteur)

    def autre(self, utilisateur):
        return self.acheteur if utilisateur.pk == self.vendeur_id else self.vendeur


class Avis(models.Model):
    """Note de 1 à 5 donnée par un participant de la vente à l'autre.

    Avis « à l'aveugle » : invisible tant que l'autre n'a pas noté, ou que le délai
    de révélation (7 jours) n'est pas écoulé. Cela évite les notes de représailles.
    """

    vente = models.ForeignKey(Vente, on_delete=models.CASCADE, related_name="avis")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="avis_donnes")
    cible = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="avis_recus")
    etoiles = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    commentaire = models.CharField(max_length=500, blank=True)
    date_creation = models.DateTimeField(auto_now_add=True)
    date_revelation = models.DateTimeField()
    visible = models.BooleanField(default=False, db_index=True)
    masque = models.BooleanField("masqué par la modération", default=False)

    class Meta:
        ordering = ["-date_creation"]
        verbose_name_plural = "avis"
        constraints = [
            models.UniqueConstraint(fields=["vente", "auteur"], name="un_avis_par_personne_et_par_vente"),
            models.CheckConstraint(condition=Q(etoiles__gte=1, etoiles__lte=5), name="etoiles_entre_1_et_5"),
        ]

    def __str__(self):
        return f"{self.etoiles}★ de {self.auteur} pour {self.cible}"
