"""Traitement des images envoyées : orientation EXIF, redimensionnement, compression.

Les connexions mobiles sont lentes et chères : toutes les photos d'annonces sont
converties en WebP (≈1200 px). Cela améliore aussi les Core Web Vitals (SEO).
"""
import io

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

FORMATS = {
    "WEBP": ("webp", {"quality": 80, "method": 4}),
    "JPEG": ("jpg", {"quality": 85, "optimize": True}),
}


def preparer_image(fichier, max_cote=None, fmt="WEBP", nom="image"):
    """Valide un fichier image et renvoie un ContentFile redimensionné/compressé."""
    max_cote = max_cote or settings.PHOTO_MAX_COTE
    if getattr(fichier, "size", 0) > settings.MAX_UPLOAD_OCTETS:
        raise ValidationError("Image trop lourde (8 Mo maximum).")
    try:
        img = Image.open(fichier)
        img.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError("Ce fichier n'est pas une image valide (JPG, PNG ou WebP).")
    img = ImageOps.exif_transpose(img)
    if fmt == "JPEG" or img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    img.thumbnail((max_cote, max_cote), Image.LANCZOS)
    extension, options = FORMATS[fmt]
    tampon = io.BytesIO()
    img.save(tampon, fmt, **options)
    return ContentFile(tampon.getvalue(), name=f"{nom}.{extension}")
