from django.conf import settings
from django.contrib.syndication.views import Feed
from django.utils.feedgenerator import Atom1Feed

from .models import Annonce


class FluxAnnonces(Feed):
    """Flux Atom des dernières annonces publiées : fraîcheur et découverte."""

    feed_type = Atom1Feed
    title = "Ocabif — nouvelles annonces"
    description = "Les dernières annonces d'occasion publiées sur Ocabif."

    def link(self):
        return settings.SITE_URL + "/annonces/"

    def items(self):
        return (
            Annonce.objects.publiees()
            .exclude(vendeur__profil__telephone_verifie=False)
            .order_by("-date_publication", "-date_creation")[:20]
        )

    def item_title(self, item):
        return item.titre

    def item_description(self, item):
        return item.description_courte

    def item_link(self, item):
        return settings.SITE_URL + item.get_absolute_url()

    def item_pubdate(self, item):
        return item.date_publication or item.date_creation

    def item_updateddate(self, item):
        return item.date_modification
