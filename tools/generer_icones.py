"""Génère les icônes de l'application (PWA) dans static/icons. Usage : python tools/generer_icones.py"""
from pathlib import Path

from PIL import Image, ImageDraw

SORTIE = Path(__file__).resolve().parent.parent / "static" / "icons"
INDIGO, OR = (27, 31, 74), (224, 165, 38)
GRAND = 1024  # dessin en grand puis réduction (bords nets)


def dessiner(plein_cadre, echelle=1.0):
    """Marque Ocabif : carré or incliné avec un « O » indigo, sur fond indigo."""
    img = Image.new("RGBA", (GRAND, GRAND), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if plein_cadre:
        d.rectangle([0, 0, GRAND, GRAND], fill=INDIGO)
    else:
        d.rounded_rectangle([0, 0, GRAND - 1, GRAND - 1], radius=int(GRAND * 0.22), fill=INDIGO)
    cote = int(GRAND * 0.56 * echelle)
    marque = Image.new("RGBA", (GRAND, GRAND), (0, 0, 0, 0))
    m = ImageDraw.Draw(marque)
    x0 = (GRAND - cote) // 2
    m.rounded_rectangle([x0, x0, x0 + cote, x0 + cote], radius=int(cote * 0.25), fill=OR)
    rayon, epaisseur = int(cote * 0.27), int(cote * 0.16)
    c = GRAND // 2
    m.ellipse([c - rayon, c - rayon, c + rayon, c + rayon], outline=INDIGO, width=epaisseur)
    img.alpha_composite(marque.rotate(6, resample=Image.BICUBIC, center=(c, c)))  # inclinaison de -6°, comme le logo
    return img


def enregistrer(img, nom, taille, fond_opaque=False):
    sortie = img.resize((taille, taille), Image.LANCZOS)
    if fond_opaque:
        sortie = sortie.convert("RGB")
    sortie.save(SORTIE / nom, optimize=True)
    print("✔", nom, f"{taille}x{taille}")


if __name__ == "__main__":
    SORTIE.mkdir(parents=True, exist_ok=True)
    normale = dessiner(plein_cadre=False)
    masquable = dessiner(plein_cadre=True, echelle=0.82)  # zone de sécurité des icônes « maskable » (80 %)
    enregistrer(normale, "icon-192.png", 192)
    enregistrer(normale, "icon-512.png", 512)
    enregistrer(masquable, "icon-maskable-512.png", 512, fond_opaque=True)
    enregistrer(dessiner(plein_cadre=True), "apple-touch-icon.png", 180, fond_opaque=True)
    enregistrer(normale, "favicon-32.png", 32)
    (SORTIE / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#1b1f4a"/>'
        '<g transform="rotate(-6 32 32)"><rect x="14" y="14" width="36" height="36" rx="9" fill="#e0a526"/>'
        '<circle cx="32" cy="32" r="9.5" fill="none" stroke="#1b1f4a" stroke-width="5.5"/></g></svg>\n'
    )
    print("✔ favicon.svg")
