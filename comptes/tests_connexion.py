from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .testutils import creer_membre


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
