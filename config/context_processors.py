from django.conf import settings
from django.templatetags.static import static

from annonces.devises import LIBELLES, TAUX


def devise(request):
    """Devise d'affichage du visiteur : cookie de préférence, sinon celle de son pays, sinon FCFA."""
    code = request.COOKIES.get("ocdevise", "")
    if code not in TAUX:
        profil = getattr(getattr(request, "user", None), "profil", None)
        code = profil.pays.devise if profil is not None and profil.pays_id else "XOF"
        if code not in TAUX:
            code = "XOF"
    return {"devise_visiteur": code, "DEVISES": LIBELLES}


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "SITE_URL": settings.SITE_URL,
        "SITE_TAGLINE": settings.SITE_TAGLINE,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "CONTACT_TELEPHONE": settings.CONTACT_TELEPHONE,
        "GOOGLE_SITE_VERIFICATION": settings.GOOGLE_SITE_VERIFICATION,
        "OG_IMAGE_DEFAUT": settings.SITE_URL + static("img/og-default.png"),
        "DEMANDE_DUREE_JOURS": settings.DEMANDE_DUREE_JOURS,
        "MAX_PHOTOS": settings.MAX_PHOTOS_PAR_ANNONCE,
        "MAX_SANS_CARTE": settings.ANNONCES_SANS_CARTE_MAX,
        "VERIF_PROVISOIRE_H": settings.VERIF_PROVISOIRE_H,
    }
