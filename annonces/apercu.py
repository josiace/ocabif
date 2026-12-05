"""Images d'aperçu (1200×630, JPEG) pour le partage WhatsApp / Facebook.

Les photos d'annonces sont en WebP, format que certains réseaux n'affichent pas toujours : on génère donc une
vignette JPEG « carte de partage » avec le prix et le titre, bien plus accrocheuse qu'un lien nu.
"""
import io
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

LARGEUR, HAUTEUR = 1200, 630
INDIGO, OR, BLANC, CLAIR = (27, 31, 74), (224, 165, 38), (255, 255, 255), (201, 204, 240)


POLICE = Path(__file__).resolve().parent.parent / "static" / "fonts" / "bricolage-grotesque-latin-wght-normal.ttf"


@lru_cache(maxsize=16)
def _police(taille, graisse=700):
    """Bricolage Grotesque (la police du site, licence OFL) ; police de secours si le fichier manque."""
    try:
        police = ImageFont.truetype(str(POLICE), taille)
        police.set_variation_by_axes([graisse])
        return police
    except (OSError, ValueError, AttributeError):
        try:
            return ImageFont.load_default(size=taille)
        except TypeError:
            return ImageFont.load_default()


def _tronquer(dessin, texte, police, largeur):
    if dessin.textlength(texte, font=police) <= largeur:
        return texte
    while texte and dessin.textlength(texte + "…", font=police) > largeur:
        texte = texte[:-1]
    return texte.rstrip() + "…"


def _lignes(dessin, texte, police, largeur, max_lignes):
    lignes, courante = [], ""
    for mot in texte.split():
        essai = f"{courante} {mot}".strip()
        if dessin.textlength(essai, font=police) <= largeur:
            courante = essai
        else:
            if courante:
                lignes.append(courante)
            courante = mot
    if courante:
        lignes.append(courante)
    if len(lignes) > max_lignes:
        lignes = lignes[:max_lignes]
        lignes[-1] = lignes[-1].rstrip(" …") + "…"
    return [_tronquer(dessin, ligne, police, largeur) for ligne in lignes]


def _jpeg(image):
    sortie = io.BytesIO()
    image.convert("RGB").save(sortie, "JPEG", quality=82, optimize=True)
    return sortie.getvalue()


def _pastille(dessin, x, y, texte, police):
    largeur = dessin.textlength(texte, font=police)
    dessin.rounded_rectangle([x, y, x + largeur + 40, y + 56], radius=28, fill=OR)
    dessin.text((x + 20, y + 28), texte, font=police, fill=INDIGO, anchor="lm")


def apercu_texte(badge, titre, ligne_or, pied):
    """Carte de partage sans photo (JPEG) : fond indigo, pastille, titre, ligne dorée (prix ou budget)."""
    return _jpeg(carte_texte(badge, titre, ligne_or, pied))


def carte_texte(badge, titre, ligne_or, pied):
    image = Image.new("RGB", (LARGEUR, HAUTEUR), INDIGO)
    d = ImageDraw.Draw(image)
    d.rectangle([0, 0, 22, HAUTEUR], fill=OR)
    _pastille(d, 72, 64, badge, _police(30))
    for taille, max_lignes in ((78, 3), (66, 3), (56, 4)):
        police_titre = _police(taille)
        lignes = _lignes(d, titre, police_titre, LARGEUR - 144, 20)
        if len(lignes) <= max_lignes:
            break
    lignes = _lignes(d, titre, police_titre, LARGEUR - 144, max_lignes)
    y = 150
    for ligne in lignes:
        d.text((72, y), ligne, font=police_titre, fill=BLANC)
        y += int(taille * 1.2)
    if ligne_or:
        d.text((72, HAUTEUR - 128), ligne_or, font=_police(58), fill=OR, anchor="ls")
    d.text((72, HAUTEUR - 56), pied, font=_police(34), fill=CLAIR, anchor="ls")
    return image


def apercu_annonce(annonce):
    """Photo de couverture recadrée + bandeau avec le prix et le titre ; carte texte s'il n'y a pas de photo."""
    prix = "Gratuit" if annonce.prix == 0 else f"{annonce.prix:,}".replace(",", " ") + " FCFA"
    badge = "VENDU" if annonce.est_vendue else "EN VENTE"
    pied = f"{annonce.ville_libelle} · Ocabif"
    photo = annonce.couverture
    if photo is None:
        return apercu_texte(badge, annonce.titre, prix, pied)
    try:
        with Image.open(photo.image) as source:
            fond = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), (LARGEUR, HAUTEUR), centering=(0.5, 0.45))
    except (OSError, ValueError):
        return apercu_texte(badge, annonce.titre, prix, pied)
    bandeau = Image.new("RGBA", (LARGEUR, HAUTEUR), (0, 0, 0, 0))
    ImageDraw.Draw(bandeau).rectangle([0, HAUTEUR - 250, LARGEUR, HAUTEUR], fill=INDIGO + (225,))
    image = Image.alpha_composite(fond.convert("RGBA"), bandeau)
    d = ImageDraw.Draw(image)
    _pastille(d, 48, 44, badge, _police(28))
    d.text((48, HAUTEUR - 170), prix, font=_police(72), fill=OR, anchor="ls")
    police_titre = _police(44)
    d.text((48, HAUTEUR - 108), _tronquer(d, annonce.titre, police_titre, LARGEUR - 96), font=police_titre, fill=BLANC, anchor="ls")
    d.text((48, HAUTEUR - 50), pied, font=_police(32), fill=CLAIR, anchor="ls")
    return _jpeg(image)
