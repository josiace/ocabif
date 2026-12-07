from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .testutils import creer_membre


class IdentifiantConnexionTests(TestCase):
    """La connexion accepte l'e-mail ou le nom d'utilisateur, même quand les deux diffèrent."""

    def setUp(self):
        cache.clear()
        self.url = reverse("comptes:connexion")
        self.membre = creer_membre(email="Aminata.Diarra@example.com")
        self.membre.username = "aminata"
        self.membre.save()

    def test_connexion_par_email(self):
        reponse = self.client.post(self.url, {"username": "aminata.diarra@example.com", "password": "motdepasse-solide-42"})
        self.assertEqual(reponse.status_code, 302)

    def test_connexion_par_nom_utilisateur(self):
        reponse = self.client.post(self.url, {"username": "aminata", "password": "motdepasse-solide-42"})
        self.assertEqual(reponse.status_code, 302)

    def test_mauvais_mot_de_passe_refuse(self):
        for identifiant in ("aminata.diarra@example.com", "aminata"):
            reponse = self.client.post(self.url, {"username": identifiant, "password": "mauvais-mot-de-passe"})
            self.assertEqual(reponse.status_code, 200)
            self.assertContains(reponse, "incorrect")


class LimitationConnexionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.membre = creer_membre()
        self.url = reverse("comptes:connexion")

    def _essayer(self, mot_de_passe):
        return self.client.post(self.url, {"username": self.membre.email, "password": mot_de_passe})

    def test_bloque_apres_10_echecs(self):
        for _ in range(10):
            reponse = self._essayer("mauvais-mot-de-passe")
        reponse = self._essayer("motdepasse-solide-42")
        self.assertEqual(reponse.status_code, 200)
        self.assertContains(reponse, "Trop de tentatives")

    def test_un_echec_ne_bloque_pas(self):
        self._essayer("mauvais-mot-de-passe")
        reponse = self._essayer("motdepasse-solide-42")
        self.assertEqual(reponse.status_code, 302)
