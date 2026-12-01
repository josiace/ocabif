"""Fabriques partagées par les tests."""
import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from annonces.models import Annonce, Categorie

User = get_user_model()
_compteur = 0


def image_test(nom="photo.png", taille=(1800, 1200), couleur=(200, 120, 40)):
    tampon = io.BytesIO()
    Image.new("RGB", taille, couleur).save(tampon, "PNG")
    return SimpleUploadedFile(nom, tampon.getvalue(), content_type="image/png")


def creer_membre(email=None, verifie=True, prenom="Aminata", nom="Diarra", staff=False):
    global _compteur
    _compteur += 1
    email = email or f"membre{_compteur}@example.com"
    u = User.objects.create_user(username=email, email=email, password="motdepasse-solide-42", first_name=prenom, last_name=nom, is_staff=staff)
    p = u.profil
    p.telephone = f"+22370{_compteur:06d}"
    p.faculte = "FMOS"
    if verifie:
        p.telephone_verifie = True
        p.statut_verification = "verifie"
    p.save()
    return u


def creer_annonce(vendeur, titre="Atlas d'anatomie Netter", statut=Annonce.PUBLIEE, prix=15000, **extra):
    categorie = Categorie.objects.first() or Categorie.objects.create(nom="Livres", slug="livres")
    a = Annonce.objects.create(
        vendeur=vendeur, categorie=categorie, titre=titre, description="Très bon état, quelques annotations au crayon.",
        prix=prix, statut=statut, **extra,
    )
    if statut == Annonce.PUBLIEE:
        a.publier()
    return a
