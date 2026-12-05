"""Tests SEO : « neufs et d'occasion », plus de promesse de vérification non garantie."""
from django.test import TestCase

from comptes.testutils import creer_membre

NAVIGATEUR = {"HTTP_USER_AGENT": "Mozilla/5.0 (Linux; Android 13) Chrome/120 Mobile"}


class SeoTextesTests(TestCase):
    def test_accueil_neufs_et_doccasion(self):
        reponse = self.client.get("/", **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("neufs et d'occasion", reponse.context["meta_description"])
        self.assertNotIn("étudiants vérifiés", reponse.content.decode())

    def test_conditions_neufs_et_doccasion(self):
        reponse = self.client.get("/conditions/", **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("neufs et d'occasion", reponse.content.decode())

    def test_pied_de_page_sans_etudiants_verifies(self):
        from django.conf import settings

        reponse = self.client.get("/", **NAVIGATEUR)
        texte = reponse.content.decode()
        self.assertNotIn("vérifiés au Mali", texte)  # l'accroche du pied de page vient de SITE_TAGLINE
        self.assertNotIn("étudiants vérifiés", settings.SITE_TAGLINE)

    def test_titre_principal_garde_occasion(self):
        reponse = self.client.get("/", **NAVIGATEUR)
        self.assertIn("d'occasion", reponse.context["meta_title"])
