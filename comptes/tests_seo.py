"""Tests SEO : « neufs et d'occasion », plus de promesse de vérification non garantie."""
from django.test import TestCase
from django.urls import reverse

from comptes.testutils import creer_membre

NAVIGATEUR = {"HTTP_USER_AGENT": "Mozilla/5.0 (Linux; Android 13) Chrome/120 Mobile"}


class SeoTextesTests(TestCase):
    def test_accueil_neufs_et_doccasion(self):
        reponse = self.client.get("/", **NAVIGATEUR)
        texte = reponse.content.decode()
        self.assertIn("neufs et d&#x27;occasion", texte)
        self.assertIn("neufs et d&#x27;occasion", reponse.context["meta_description"])
        self.assertNotIn("étudiants vérifiés", texte)

    def test_conditions_neufs_et_doccasion(self):
        reponse = self.client.get(reverse("annonces:conditions"), **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("neufs et d&#x27;occasion", reponse.content.decode())

    def test_pied_de_page_sans_etudiants_verifies(self):
        reponse = self.client.get("/", **NAVIGATEUR)
        texte = reponse.content.decode()
        self.assertIn("neufs et d&#x27;occasion", texte)  # accroche du pied de page (SITE_TAGLINE)
        self.assertNotIn("vérifiés au Mali", texte)

    def test_titre_principal_garde_occasion(self):
        reponse = self.client.get("/", **NAVIGATEUR)
        self.assertIn("d&#x27;occasion", reponse.context["meta_title"])
