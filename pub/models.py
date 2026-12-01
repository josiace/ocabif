from django.db import models


class CarteProjet(models.Model):
    """Carte de promotion croisée pour un autre projet, gérée depuis l'administration."""

    EMPLACEMENTS = [
        ("accueil", "Page d'accueil"),
        ("bas_de_page", "Bas de page (toutes les pages)"),
        ("apres_publication", "Après la publication d'une annonce"),
        ("apres_vente", "Après avoir marqué une vente"),
    ]

    titre = models.CharField(max_length=60)
    accroche = models.CharField(max_length=140)
    image = models.ImageField(upload_to="pub/", blank=True)
    lien = models.URLField()
    emplacement = models.CharField(max_length=20, choices=EMPLACEMENTS, default="bas_de_page", db_index=True)
    actif = models.BooleanField(default=True)
    ordre = models.PositiveSmallIntegerField(default=0)
    clics = models.PositiveIntegerField(default=0, editable=False)
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["ordre", "-date_creation"]
        verbose_name = "carte projet"
        verbose_name_plural = "cartes projets"

    def __str__(self):
        return f"{self.titre} ({self.get_emplacement_display()})"
