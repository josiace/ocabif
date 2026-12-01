import io
import unicodedata

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from PIL import Image, ImageDraw, ImageFont

from annonces.models import Annonce, Categorie, PhotoAnnonce
from pub.models import CarteProjet

User = get_user_model()
MOT_DE_PASSE = "demo-ocabif-2026"

ANNONCES = [
    ("Atlas d'anatomie Netter 7e édition", "livres-de-medecine", 18000, "tres_bon", "FMOS"),
    ("Stéthoscope Littmann Classic III", "materiel-de-medecine", 35000, "bon", "FMOS"),
    ("Blouse blanche taille M (portée 1 an)", "materiel-de-medecine", 4000, "tres_bon", "Badalabougou"),
    ("Tecno Spark 10 128 Go avec chargeur", "telephones", 65000, "bon", "ACI 2000"),
    ("Ventilateur sur pied 3 vitesses", "electromenager", 12000, "bon", "Cité universitaire"),
    ("Annales corrigées de droit civil", "annales-et-polycopies", 2500, "neuf", "Faculté de droit"),
]


PALETTES = [((27, 31, 74), (224, 165, 38)), ((16, 82, 64), (240, 200, 90)), ((88, 32, 96), (245, 170, 120)), ((20, 70, 110), (160, 220, 240)), ((110, 40, 40), (250, 200, 150)), ((50, 50, 60), (230, 190, 90))]


def photo(texte, indice):
    """Visuel de démonstration : dégradé + motif + titre (remplacé par de vraies photos en production)."""
    fond, accent = PALETTES[indice % len(PALETTES)]
    img = Image.new("RGB", (1000, 1250), fond)
    d = ImageDraw.Draw(img)
    for y in range(1250):  # dégradé vertical
        t = y / 1250
        d.line([(0, y), (1000, y)], fill=tuple(int(fond[i] * (1 - .35 * t) + 255 * .05 * t) for i in range(3)))
    for x in range(-100, 1100, 120):  # losanges inspirés du bogolan
        for y in range(80, 1250, 120):
            d.polygon([(x, y - 22), (x + 22, y), (x, y + 22), (x - 22, y)], outline=accent)
    police = ImageFont.load_default(size=74)
    texte = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    mots, lignes, ligne = texte.split(), [], ""
    for m in mots:
        if len(ligne + " " + m) > 16:
            lignes.append(ligne); ligne = m
        else:
            ligne = (ligne + " " + m).strip()
    lignes.append(ligne)
    y = 520
    for l in lignes[:4]:
        d.text((70, y), l, fill=(255, 255, 255), font=police)
        y += 92
    d.rectangle([70, y + 20, 270, y + 28], fill=accent)
    tampon = io.BytesIO()
    img.save(tampon, "WEBP", quality=82)
    return ContentFile(tampon.getvalue(), name="demo.webp")


class Command(BaseCommand):
    help = "Données de démonstration (développement uniquement)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Réservé au mode développement (DEBUG=1).")
        call = self.stdout.write
        membres = []
        for email, prenom, nom in [("demo.vendeur@example.com", "Moussa", "Traoré"), ("demo.acheteur@example.com", "Awa", "Sidibé")]:
            u, cree = User.objects.get_or_create(username=email, defaults={"email": email, "first_name": prenom, "last_name": nom})
            if cree:
                u.set_password(MOT_DE_PASSE)
                u.save()
            p = u.profil
            p.telephone = "+223701" + ("11111" if prenom == "Moussa" else "22222")
            p.telephone_verifie, p.statut_verification, p.faculte = True, "verifie", "FMOS"
            p.save()
            membres.append(u)
        if not Annonce.objects.filter(vendeur=membres[0]).exists():
            for i, (titre, slug, prix, etat, lieu) in enumerate(ANNONCES):
                categorie = Categorie.objects.get(slug=slug)
                a = Annonce.objects.create(vendeur=membres[0], categorie=categorie, titre=titre, prix=prix, etat=etat, lieu=lieu,
                                           negociable=bool(i % 2), description=f"{titre}. Très bien entretenu, vendu car plus besoin. Remise en main propre sur le campus.")
                for n in range(2):
                    ph = PhotoAnnonce(annonce=a, ordre=n)
                    ph.image.save(f"demo{i}{n}.webp", photo(titre, i + n), save=True)
                a.publier()
        CarteProjet.objects.get_or_create(titre="Condimat", defaults={"accroche": "Vos ingrédients livrés chez vous à Bamako.", "lien": "https://example.com/condimat", "emplacement": "bas_de_page"})
        call(self.style.SUCCESS(f"Démo prête. Comptes : demo.vendeur@example.com / demo.acheteur@example.com — mot de passe : {MOT_DE_PASSE}"))
