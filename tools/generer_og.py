"""Génère l'image de partage par défaut (static/img/og-default.png). Usage : python tools/generer_og.py"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from annonces.apercu import carte_texte  # noqa: E402

if __name__ == "__main__":
    image = carte_texte("OCABIF", "Achetez et vendez d'occasion entre étudiants à Bamako", "Étudiants vérifiés · Messagerie intégrée", "Ocabif · Mali")
    image.save(RACINE / "static" / "img" / "og-default.png", optimize=True)
    print("✔ static/img/og-default.png")
