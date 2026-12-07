from django.test import TestCase
from django.urls import reverse
from django.utils.html import escape

from comptes.models import Pays, Quartier, Ville
from comptes.testutils import bamako, creer_annonce, creer_demande, creer_membre

from annonces.models import Annonce


def autre_ville_avec_quartier(nom="Sikasso", quartier_nom="Wayerma"):
    ville, _ = Ville.objects.get_or_create(pays=Pays.objects.get(code="ML"), nom=nom, defaults={"validee": True})
    quartier, _ = Quartier.objects.get_or_create(ville=ville, nom=quartier_nom, defaults={"validee": True})
    return ville, quartier


class PorteeMembreConnecteTests(TestCase):
    def setUp(self):
        self.membre = creer_membre()
        self.ville, self.quartier = bamako()
        self.client.force_login(self.membre)
        self.chez_lui = creer_annonce(self.membre, "Tabouret du quartier", quartier=self.quartier)
        sogoniko, _ = Quartier.objects.get_or_create(ville=self.ville, nom="Sogoniko", defaults={"validee": True})
        self.ailleurs_dans_ma_ville = creer_annonce(self.membre, "Étagère Sogoniko", quartier=sogoniko)
        autre_ville, autre_quartier = autre_ville_avec_quartier()
        self.autre_quartier = creer_annonce(self.membre, "Lit superposé ailleurs", ville=autre_ville, quartier=autre_quartier)
        etranger = Pays.objects.get_or_create(code="CI", defaults={"nom": "Côte d'Ivoire", "devise": "XOF"})[0]
        ville_ci = Ville.objects.create(pays=etranger, nom="Abidjan", validee=True)
        self.a_letranger = creer_annonce(self.membre, "Ventilateur Abidjan", pays=etranger, ville=ville_ci)

    def test_par_defaut_ma_ville_mon_quartier_dabord(self):
        r = self.client.get(reverse("annonces:liste"))
        self.assertContains(r, "Tabouret du quartier")
        self.assertContains(r, "Étagère Sogoniko")
        self.assertNotContains(r, "Ventilateur Abidjan")

    def test_tri_en_base_mon_quartier_puis_le_reste_de_ma_ville(self):
        r = self.client.get(reverse("annonces:liste"))
        contenu = r.content.decode()
        self.assertLess(contenu.index("Tabouret du quartier"), contenu.index("Étagère Sogoniko"))

    def test_filtre_mon_quartier_reste_disponible(self):
        r = self.client.get(reverse("annonces:liste") + "?portee=quartier")
        self.assertContains(r, "Tabouret du quartier")
        self.assertNotContains(r, "Ventilateur Abidjan")

    def test_filtre_ma_ville(self):
        r = self.client.get(reverse("annonces:liste") + "?portee=ville")
        self.assertContains(r, "Tabouret du quartier")
        self.assertContains(r, "Étagère Sogoniko")
        self.assertNotContains(r, "Ventilateur Abidjan")

    def test_autres_pays_uniquement_avec_voir_partout(self):
        r = self.client.get(reverse("annonces:liste") + "?portee=pays")
        self.assertNotContains(r, "Ventilateur Abidjan")
        r = self.client.get(reverse("annonces:liste") + "?portee=partout")
        self.assertContains(r, "Ventilateur Abidjan")

    def test_barre_des_portees_sans_url_parametree_pour_le_defaut(self):
        r = self.client.get(reverse("annonces:liste"))
        self.assertContains(r, "Mon quartier")
        self.assertContains(r, "Ma ville")
        self.assertContains(r, "Partout")
        self.assertContains(r, 'href="/annonces/"')  # Ma ville : portée par défaut, URL propre
        self.assertContains(r, 'href="/annonces/?portee=quartier"')
        self.assertContains(r, 'href="/annonces/?portee=partout"')


class PorteeVisiteurAnonymeTests(TestCase):
    def setUp(self):
        self.ville, self.quartier = bamako()
        self.vendeur = creer_membre()
        creer_annonce(self.vendeur, "Atlas du quartier", quartier=self.quartier)
        autre_ville, autre_quartier = autre_ville_avec_quartier()
        creer_annonce(self.vendeur, "Table de Sikasso", ville=autre_ville, quartier=autre_quartier)

    def test_sans_choix_tout_afficher_et_proposer_de_choisir(self):
        r = self.client.get(reverse("annonces:liste"))
        self.assertContains(r, "Atlas du quartier")
        self.assertContains(r, "Table de Sikasso")
        self.assertContains(r, "Choisir ma ville")

    def test_choix_memoire_dans_le_cookie(self):
        r = self.client.post(
            reverse("comptes:choisir_lieu"),
            {"pays": "ML", "ville": str(self.ville.pk), "quartier": str(self.quartier.pk), "next": "/annonces/"},
        )
        self.assertEqual(r.status_code, 302)
        self.assertIn("oclieu", r.cookies)
        self.client.cookies[r.cookies["oclieu"].key] = r.cookies["oclieu"].value
        r = self.client.get(reverse("annonces:liste"))
        self.assertContains(r, "Atlas du quartier")
        contenu = r.content.decode()
        self.assertLess(contenu.index("Atlas du quartier"), contenu.index("Table de Sikasso"))

    def test_contenu_indexe_independant_du_cookie(self):
        # Le robot (sans cookie, sans portée explicite) voit tout : le contenu indexé ne dépend pas du cookie.
        avec_cookie = self.client
        avec_cookie.cookies["oclieu"] = f"ML|{self.ville.pk}|{self.quartier.pk}"
        contenu_membre = avec_cookie.get(reverse("annonces:liste")).content
        robot = self.client_class()
        contenu_robot = robot.get(reverse("annonces:liste")).content
        # La liste principale (indexée) du robot contient tout ; celle du membre est limitée à sa ville.
        self.assertIn(b'"name": "Table de Sikasso"', contenu_robot)
        self.assertNotIn(b'"name": "Table de Sikasso"', contenu_membre)

    def test_portee_explicite_en_noindex_et_canonique_propre(self):
        r = self.client.get(reverse("annonces:liste") + "?portee=ville")
        self.assertContains(r, "noindex")
        r = self.client.get(reverse("annonces:liste"))
        self.assertContains(r, 'rel="canonical" href="http://localhost:8000/annonces/"')


class ElargissementTests(TestCase):
    def setUp(self):
        self.membre = creer_membre()
        self.ville, self.quartier = bamako()
        self.client.force_login(self.membre)
        creer_annonce(self.membre, "Seule annonce du quartier", quartier=self.quartier)
        sogoniko, _ = Quartier.objects.get_or_create(ville=self.ville, nom="Sogoniko", defaults={"validee": True})
        creer_annonce(self.membre, "Annonce autre quartier", quartier=sogoniko)
        autre_ville, autre_quartier = autre_ville_avec_quartier()
        creer_annonce(self.membre, "Annonce d'une autre ville", ville=autre_ville, quartier=autre_quartier)

    def test_peu_de_resultats_section_elargie_dans_votre_ville(self):
        r = self.client.get(reverse("annonces:liste") + "?portee=quartier")
        self.assertContains(r, "Élargi — dans votre ville")
        self.assertContains(r, "Annonce autre quartier")

    def test_par_defaut_section_elargie_dans_votre_pays(self):
        r = self.client.get(reverse("annonces:liste"))
        self.assertContains(r, "Élargi — dans votre pays")
        self.assertContains(r, escape("Annonce d'une autre ville"))

    def test_page_jamais_vide_meme_sans_annonce_dans_la_ville(self):
        Annonce.objects.exclude(titre="Seule annonce du quartier").update(statut=Annonce.BROUILLON)
        r = self.client.get(reverse("annonces:liste") + "?portee=ville")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Rien ne correspond")


class ElargissementFiltresTests(TestCase):
    """L'élargissement géographique applique les mêmes filtres que la liste : jamais d'objet hors recherche."""

    def setUp(self):
        self.membre = creer_membre()
        self.ville, self.quartier = bamako()
        self.client.force_login(self.membre)
        creer_annonce(self.membre, "Blouse blanche", quartier=self.quartier)
        sogoniko, _ = Quartier.objects.get_or_create(ville=self.ville, nom="Sogoniko", defaults={"validee": True})
        creer_annonce(self.membre, "Blouse fleurie", quartier=sogoniko)
        creer_annonce(self.membre, "Table basse", quartier=sogoniko)
        autre_ville, autre_quartier = autre_ville_avec_quartier()
        creer_annonce(self.membre, "Blouse rouge", ville=autre_ville, quartier=autre_quartier)
        creer_annonce(self.membre, "Armoire en bois", ville=autre_ville, quartier=autre_quartier)

    def test_elargi_ville_respecte_la_recherche(self):
        r = self.client.get(reverse("annonces:liste") + "?portee=quartier&q=blouse")
        self.assertContains(r, "Élargi — dans votre ville")
        self.assertContains(r, "Blouse fleurie")
        self.assertNotContains(r, "Table basse")
        self.assertNotContains(r, "Blouse rouge")
        self.assertNotContains(r, "Armoire en bois")

    def test_elargi_pays_respecte_la_recherche(self):
        r = self.client.get(reverse("annonces:liste") + "?q=blouse")
        self.assertContains(r, "Élargi — dans votre pays")
        self.assertContains(r, "Blouse rouge")
        self.assertNotContains(r, "Table basse")
        self.assertNotContains(r, "Armoire en bois")

    def test_secours_partout_respecte_la_recherche(self):
        r = self.client.get(reverse("annonces:liste") + "?portee=quartier&q=armoire")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Blouse fleurie")
        self.assertNotContains(r, "Table basse")
        self.assertNotContains(r, "Blouse rouge")
        self.assertContains(r, "Armoire en bois")  # seule l'armoire correspond, dans la section partout
        self.assertContains(r, "nouveautés partout")

    def test_recherche_sans_aucun_resultat_partout(self):
        r = self.client.get(reverse("annonces:liste") + "?portee=quartier&q=v%C3%A9lo")
        self.assertContains(r, "Rien ne correspond")
        self.assertNotContains(r, "Blouse")
        self.assertNotContains(r, "Armoire")


class AccueilProximiteTests(TestCase):
    def setUp(self):
        self.membre = creer_membre()
        self.ville, self.quartier = bamako()
        self.client.force_login(self.membre)
        creer_annonce(self.membre, "Chez moi", quartier=self.quartier)
        sogoniko, _ = Quartier.objects.get_or_create(ville=self.ville, nom="Sogoniko", defaults={"validee": True})
        creer_annonce(self.membre, "Ailleurs dans Bamako", quartier=sogoniko)
        autre_ville, autre_quartier = autre_ville_avec_quartier()
        creer_annonce(self.membre, "Ailleurs au Mali", ville=autre_ville, quartier=autre_quartier)

    def test_sections_titrees_quartier_puis_ville(self):
        r = self.client.get("/")
        self.assertContains(r, "Près de vous — Badalabougou")
        self.assertContains(r, "Dans votre ville — Bamako")
        contenu = r.content.decode()
        self.assertLess(contenu.index("Chez moi"), contenu.index("Ailleurs au Mali"))

    def test_anonyme_sans_lieu_voit_une_seule_section_tout(self):
        self.client.logout()
        r = self.client.get("/")
        self.assertContains(r, "Vient d&#x27;arriver")
        self.assertContains(r, "Chez moi")
        self.assertContains(r, "Ailleurs au Mali")


class JeChercheProximiteTests(TestCase):
    def setUp(self):
        self.membre = creer_membre()
        self.ville, self.quartier = bamako()
        self.client.force_login(self.membre)
        creer_demande(self.membre, "Recherche dans mon quartier", quartier=self.quartier)
        autre_ville, autre_quartier = autre_ville_avec_quartier()
        creer_demande(self.membre, "Recherche de Sikasso", ville=autre_ville, quartier=autre_quartier)

    def test_liste_je_cherche_filtree_par_proximite(self):
        r = self.client.get(reverse("demandes:liste"))
        self.assertContains(r, "Recherche dans mon quartier")
        contenu = r.content.decode()
        self.assertLess(contenu.index("Recherche dans mon quartier"), contenu.index("Recherche de Sikasso"))
        r = self.client.get(reverse("demandes:liste") + "?portee=partout")
        self.assertContains(r, "Recherche de Sikasso")
