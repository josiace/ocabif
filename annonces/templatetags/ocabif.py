from urllib.parse import quote

from django import template
from django.conf import settings
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def fcfa(valeur):
    """15000 -> '15 000 FCFA' (espace insécable) ; 0 -> 'Gratuit'."""
    try:
        n = int(valeur)
    except (TypeError, ValueError):
        return ""
    if n == 0:
        return "Gratuit"
    return f"{n:,}".replace(",", " ") + " FCFA"


@register.filter
def etoiles(moyenne):
    """4.6 -> ★★★★★ (arrondi) avec étoiles vides pour le reste."""
    try:
        n = round(float(moyenne))
    except (TypeError, ValueError):
        return ""
    n = max(0, min(5, n))
    return mark_safe(f'<span class="etoiles" aria-hidden="true">{"★" * n}{"☆" * (5 - n)}</span>')


@register.filter
def note_fr(moyenne):
    try:
        return f"{float(moyenne):.1f}".replace(".", ",")
    except (TypeError, ValueError):
        return ""


@register.simple_tag
def page_url(request, page):
    """Conserve les filtres de recherche en changeant de page."""
    params = request.GET.copy()
    params["page"] = page
    return "?" + params.urlencode()


ICONES_CATEGORIES = {
    "livres-et-cours": "book-open", "materiel-de-medecine": "stethoscope", "telephones-et-electronique": "smartphone",
    "vetements-et-chaussures": "shirt", "maison-et-mobilier": "sofa", "sport-musique-et-loisirs": "music",
    "transport": "bike", "autres": "package",
}


@register.simple_tag
def icone(nom, classe=""):
    """Icône du sprite (templates/partials/icones.html) : {% icone "house" %}."""
    from django.utils.html import format_html
    return format_html('<svg class="ic {}" aria-hidden="true" focusable="false"><use href="#i-{}"/></svg>', classe, nom)


@register.filter
def icone_categorie(categorie):
    """Nom d'icône d'une catégorie (celle du parent pour une sous-catégorie)."""
    racine = categorie.parent if getattr(categorie, "parent_id", None) else categorie
    return ICONES_CATEGORIES.get(racine.slug, "tag")


@register.filter
def prix_html(valeur):
    """15000 -> <span class="prix-n">15 000</span> <span class="prix-u">FCFA</span> (typographie du prix)."""
    from django.utils.html import format_html
    try:
        n = int(valeur)
    except (TypeError, ValueError):
        return ""
    if n == 0:
        return format_html('<span class="prix-n">{}</span>', "Gratuit")
    return format_html('<span class="prix-n">{}</span> <span class="prix-u">FCFA</span>', f"{n:,}".replace(",", " "))


@register.simple_tag(takes_context=True)
def prix_local(context, valeur):
    """Prix en FCFA (référence), suivi de « ≈ » dans la devise du visiteur si différente."""
    from django.utils.html import format_html

    from ..devises import SYMBOLES, convertir

    de_base = prix_html(valeur)
    if not de_base:
        return ""
    try:
        prix = int(valeur)
    except (TypeError, ValueError):
        return de_base
    if prix <= 0:
        return de_base
    devise = context.get("devise_visiteur", "XOF")
    montant = convertir(prix, devise)
    if montant is None:
        return de_base
    return format_html(
        '{} <span class="prix-conv">≈ {} {}</span>',
        de_base, f"{montant:,}".replace(",", " "), SYMBOLES.get(devise, devise),
    )


@register.filter
def initiale(texte):
    texte = (texte or "").strip()
    return texte[:1].upper() if texte else "?"


@register.inclusion_tag("partials/partager.html")
def partager(titre, texte, chemin):
    """Boutons de partage (WhatsApp, Telegram, Facebook, copier le lien, partage natif du téléphone).

    `chemin` = chemin de la page (ex. annonce.get_absolute_url) ; l'URL absolue est construite avec SITE_URL.
    Les liens des réseaux portent utm_source pour qu'un outil de mesure distingue les visites venues du partage.
    """
    url = settings.SITE_URL + chemin

    def suivi(source):
        return f"{url}?utm_source={source}&utm_medium=partage"

    return {
        "titre": titre, "texte": texte, "url": url,
        "whatsapp": "https://wa.me/?text=" + quote(f"{texte} {suivi('whatsapp')}"),
        "telegram": f"https://t.me/share/url?url={quote(suivi('telegram'))}&text={quote(texte)}",
        "facebook": "https://www.facebook.com/sharer/sharer.php?u=" + quote(suivi("facebook")),
    }
