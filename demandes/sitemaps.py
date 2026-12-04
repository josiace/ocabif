from annonces.sitemaps import _Base

from .models import Demande


class DemandesSitemap(_Base):
    changefreq = "daily"
    priority = 0.6

    def items(self):
        # Hors sitemap : recherches des auteurs au téléphone pas encore confirmé (vérification en cours).
        return (
            Demande.objects.visibles()
            .exclude(auteur__profil__telephone_verifie=False)
            .order_by("-date_modification")
        )

    def lastmod(self, obj):
        return obj.date_modification
