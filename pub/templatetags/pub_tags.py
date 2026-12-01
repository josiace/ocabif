from django import template

from pub.models import CarteProjet

register = template.Library()


@register.inclusion_tag("pub/_cartes.html")
def cartes_pub(emplacement, limite=3):
    """Affiche au plus `limite` cartes actives pour un emplacement (voir l'admin)."""
    cartes = CarteProjet.objects.filter(actif=True, emplacement=emplacement)[:limite]
    return {"cartes": cartes, "emplacement": emplacement}
