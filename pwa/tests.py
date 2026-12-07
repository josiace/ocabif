import json

from django.contrib.staticfiles import finders

from django.test import TestCase
from django.urls import reverse

from comptes.testutils import creer_annonce, creer_membre


class ManifesteTests(TestCase):
    def test_manifeste_valide(self):
        r = self.client.get("/manifest.webmanifest")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r["Content-Type"].startswith("application/manifest+json"))
        m = json.loads(r.content)
        self.assertEqual((m["display"], m["scope"], m["start_url"], m["lang"]), ("standalone", "/", "/", "fr"))
        tailles = {(i["sizes"], i["purpose"]) for i in m["icons"]}
        self.assertIn(("192x192", "any"), tailles)
        self.assertIn(("512x512", "maskable"), tailles)
        for icone in m["icons"]:  # chaque icône est réellement servie
            self.assertIsNotNone(finders.find(icone["src"].removeprefix("/static/")), icone["src"])

    def test_page_reference_le_manifeste_et_les_icones(self):
        html = self.client.get("/").content.decode()
        self.assertIn('rel="manifest"', html)
        self.assertIn("apple-touch-icon", html)
        self.assertIn("pwa.js", html)
        self.assertIn('id="intro"', html)                         # intro de première visite


class ServiceWorkerTests(TestCase):
    def test_servi_a_la_racine_sans_cache_navigateur(self):
        r = self.client.get("/sw.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r["Content-Type"])
        self.assertEqual(r["Service-Worker-Allowed"], "/")
        self.assertIn("no-cache", r["Cache-Control"])
        self.assertIn("noindex", r["X-Robots-Tag"])

    def test_contenu_securise(self):
        js = self.client.get("/sw.js").content.decode()
        self.assertIn('requete.method !== "GET"', js)           # jamais de POST
        self.assertIn("X-Ocabif-Hors-Ligne", js)                 # seulement les pages signalées
        self.assertIn(reverse("pwa:hors_ligne"), js)
        self.assertIn(reverse("pwa:demarrage"), js)
        self.assertNotIn("{{", js)                               # gabarit entièrement rendu
        self.assertNotIn("{%", js)

    def test_version_stable(self):
        a = self.client.get("/sw.js").content
        b = self.client.get("/sw.js").content
        self.assertEqual(a, b)

    def test_page_hors_ligne(self):
        r = self.client.get(reverse("pwa:hors_ligne"))
        self.assertContains(r, "Pas de connexion")
        self.assertIn("noindex", r["X-Robots-Tag"])

    def test_page_demarrage(self):
        r = self.client.get(reverse("pwa:demarrage"))
        self.assertContains(r, "démarre")
        self.assertContains(r, "près de chez vous")               # slogan de marque
        self.assertIn("noindex", r["X-Robots-Tag"])
        self.assertIsNone(r.get("X-Ocabif-Hors-Ligne"))          # jamais gardée comme page hors ligne


class PagesGardablesTests(TestCase):
    """Le serveur n'autorise la copie hors ligne que pour les pages publiques sans donnée privée."""

    def test_pages_publiques_marquees(self):
        annonce = creer_annonce(creer_membre())
        for url in ("/", reverse("annonces:liste"), annonce.get_absolute_url()):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertEqual(r.get("X-Ocabif-Hors-Ligne"), "1", url)

    def test_pages_privees_jamais_marquees(self):
        membre = creer_membre()
        self.client.force_login(membre)
        for url in (reverse("comptes:mon_compte"), reverse("messagerie:liste"), reverse("annonces:mes_annonces"), reverse("annonces:creer")):
            r = self.client.get(url)
            self.assertNotEqual(r.get("X-Ocabif-Hors-Ligne"), "1", url)

    def test_page_avec_message_flash_jamais_marquee(self):
        from django.contrib import messages
        from django.test import RequestFactory  # noqa: F401
        membre = creer_membre()
        self.client.force_login(membre)
        annonce = creer_annonce(membre)
        self.client.post(reverse("annonces:depublier", args=[annonce.pk]))  # pose un message flash
        r = self.client.get("/")
        self.assertNotEqual(r.get("X-Ocabif-Hors-Ligne"), "1")
        self.assertEqual(self.client.get("/").get("X-Ocabif-Hors-Ligne"), "1")  # message consommé : redevient gardable

    def test_post_et_erreurs_non_marques(self):
        self.assertIsNone(self.client.get("/page-qui-n-existe-pas/").get("X-Ocabif-Hors-Ligne"))
        self.assertIsNone(self.client.get("/sitemap.xml").get("X-Ocabif-Hors-Ligne"))
        self.assertIsNone(self.client.get("/robots.txt").get("X-Ocabif-Hors-Ligne"))

    def test_deconnexion_declenche_le_nettoyage(self):
        membre = creer_membre()
        self.client.force_login(membre)
        self.assertContains(self.client.get(reverse("comptes:mon_compte")), "data-vider-cache")
