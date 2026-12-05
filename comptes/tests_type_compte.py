"""Partie 1 : ouverture à tous — type de compte Étudiant ou Particulier."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Profil
from .testutils import donnees_inscription

User = get_user_model()


class TypeCompteTests(TestCase):
    def setUp(self):
        self.donnees = donnees_inscription(email="compte@example.com")

    def test_inscription_etudiant_avec_filiere(self):
        r = self.client.post(reverse("comptes:inscription"), self.donnees)
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(email="compte@example.com")
        self.assertEqual(u.profil.type_compte, Profil.ETUDIANT)
        self.assertTrue(u.profil.filiere_id)

    def test_inscription_particulier_sans_filiere(self):
        d = {**self.donnees, "type_compte": "particulier"}
        d.pop("filiere")
        r = self.client.post(reverse("comptes:inscription"), d)
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(email="compte@example.com")
        self.assertEqual(u.profil.type_compte, Profil.PARTICULIER)
        self.assertIsNone(u.profil.filiere_id)

    def test_filiere_obligatoire_pour_etudiant_controle_serveur(self):
        d = {**self.donnees}
        d.pop("filiere")
        r = self.client.post(reverse("comptes:inscription"), d)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Choisissez votre filière.", r.context["form"].errors.get("filiere", []))
        self.assertFalse(User.objects.filter(email="compte@example.com").exists())

    def test_type_compte_obligatoire(self):
        d = {**self.donnees}
        d.pop("type_compte")
        r = self.client.post(reverse("comptes:inscription"), d)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Choisissez : \u00e9tudiant ou particulier.")
        self.assertFalse(User.objects.filter(email="compte@example.com").exists())

    def test_filiere_saisie_par_un_particulier_est_conservee(self):
        d = {**self.donnees, "type_compte": "particulier"}
        r = self.client.post(reverse("comptes:inscription"), d)
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(email="compte@example.com")
        self.assertEqual(u.profil.type_compte, Profil.PARTICULIER)
        self.assertTrue(u.profil.filiere_id)

    def test_les_comptes_existants_restent_etudiants(self):
        u = User.objects.create_user(username="ancien@example.com", email="ancien@example.com", password="motdepasse-solide-42")
        self.assertEqual(u.profil.type_compte, Profil.ETUDIANT)

    def test_page_inscription_propose_les_deux_choix(self):
        r = self.client.get(reverse("comptes:inscription"))
        self.assertContains(r, "Particulier")
        self.assertNotContains(r, "Créer un compte étudiant")
