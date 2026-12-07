from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from .models import Annonce, Categorie


class _Base(Sitemap):
    protocol = "http" if settings.DEBUG else "https"


class AnnoncesSitemap(_Base):
    changefreq = "daily"
    priority = 0.8

    def items(self):
        # Hors sitemap : annonces des vendeurs au téléphone pas encore confirmé (vérification en cours).
        return (
            Annonce.objects.publiees()
            .exclude(vendeur__profil__telephone_verifie=False)
            .order_by("-date_modification")
        )

    def lastmod(self, obj):
        return obj.date_modification


class CategoriesSitemap(_Base):
    changefreq = "daily"
    priority = 0.9

    def items(self):
        return Categorie.objects.all()


class PagesSitemap(_Base):
    changefreq = "monthly"
    priority = 0.5

    def items(self):
        return ["annonces:accueil", "annonces:liste", "demandes:liste", "annonces:a_propos", "annonces:conditions", "annonces:confidentialite", "annonces:securite"]

    def location(self, item):
        return reverse(item)


SITEMAPS = {"pages": PagesSitemap, "categories": CategoriesSitemap, "annonces": AnnoncesSitemap}
