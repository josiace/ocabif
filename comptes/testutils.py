"""Fabriques partagées par les tests."""
import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from annonces.models import Annonce, Categorie
from demandes.models import Demande

from .models import Filiere, Pays, Quartier, Ville

User = get_user_model()
_compteur = 0


def bamako():
    """Ville de Bamako et son quartier de test (listes semées par la migration 0015)."""
    ville = Ville.objects.get(pays__code="ML", nom="Bamako")
    quartier = ville.quartiers.get(nom="Badalabougou")
    return ville, quartier


def donnees_lieu():
    """Charge utile pays/ville/quartier pour les formulaires d'annonce et de recherche."""
    ville, quartier = bamako()
    return {"pays": "ML", "ville": str(ville.pk), "quartier": str(quartier.pk)}


def donnees_inscription(email="fatou@example.com", telephone="76 11 22 33", **remplacements):
    """Charge utile d'inscription complète (pays/ville/quartier/filière issus des listes semées)."""
    donnees = {
        "first_name": "Fatoumata", "last_name": "Keita", "email": email, "telephone": telephone,
        "type_compte": "etudiant",
        "pays": "ML", "ville": str(Ville.objects.get(pays__code="ML", nom="Bamako").pk),
        "quartier": str(Quartier.objects.get(ville__nom="Bamako", nom="Badalabougou").pk),
        "filiere": str(Filiere.objects.order_by("nom").first().pk),
        "password1": "un-mot-de-passe-solide-9", "password2": "un-mot-de-passe-solide-9", "accepte": "on",
    }
    donnees.update(remplacements)
    return donnees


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
    ville, quartier = bamako()
    p.pays_id = ville.pays_id
    p.ville = ville
    p.quartier = quartier
    p.filiere = Filiere.objects.order_by("nom").first()
    if verifie:
        p.telephone_verifie = True
        p.statut_verification = "verifie"
    p.save()
    return u


def creer_demande(auteur, titre="Atlas d'anatomie Netter", **extra):
    categorie = Categorie.objects.first() or Categorie.objects.create(nom="Livres", slug="livres")
    ville, quartier = bamako()
    if "ville" not in extra:
        extra["ville"] = ville
        extra.setdefault("quartier", quartier)
    extra.setdefault("pays_id", extra["ville"].pays_id if extra["ville"] else None)
    return Demande.objects.create(
        auteur=auteur, categorie=categorie, titre=titre, description="Édition récente, état correct.",
        budget_max=extra.pop("budget_max", 15000), **extra,
    )


def creer_annonce(vendeur, titre="Atlas d'anatomie Netter", statut=Annonce.PUBLIEE, prix=15000, **extra):
    categorie = Categorie.objects.first() or Categorie.objects.create(nom="Livres", slug="livres")
    ville, quartier = bamako()
    if "ville" not in extra:
        extra["ville"] = ville
        extra.setdefault("quartier", quartier)
    extra.setdefault("pays_id", extra["ville"].pays_id if extra["ville"] else None)
    a = Annonce.objects.create(
        vendeur=vendeur, categorie=categorie, titre=titre, description="Très bon état, quelques annotations au crayon.",
        prix=prix, statut=statut, **extra,
    )
    if statut == Annonce.PUBLIEE:
        a.publier()
    return a
