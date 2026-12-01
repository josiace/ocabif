from annonces.sitemaps import _Base

from .models import Demande


class DemandesSitemap(_Base):
    changefreq = "daily"
    priority = 0.6

    def items(self):
        return Demande.objects.actives().order_by("-date_modification")

    def lastmod(self, obj):
        return obj.date_modification
