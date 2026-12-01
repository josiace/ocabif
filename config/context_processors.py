from django.conf import settings
from django.templatetags.static import static


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "SITE_URL": settings.SITE_URL,
        "SITE_TAGLINE": settings.SITE_TAGLINE,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "OG_IMAGE_DEFAUT": settings.SITE_URL + static("img/og-default.png"),
        "DEMANDE_DUREE_JOURS": settings.DEMANDE_DUREE_JOURS,
        "MAX_PHOTOS": settings.MAX_PHOTOS_PAR_ANNONCE,
    }
