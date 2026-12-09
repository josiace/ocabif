import tempfile
from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from comptes.testutils import bamako, creer_annonce, creer_membre, donnees_lieu, image_test

from .images import preparer_image
from .models import Annonce, Categorie

MEDIA = tempfile.mkdtemp(prefix="ocabif-media-")


class ImageTests(TestCase):
    def test_conversion_webp_et_redimensionnement(self):
        resultat = preparer_image(image_test(taille=(3000, 2000)))
        self.assertTrue(resultat.name.endswith(".webp"))
        img = Image.open(resultat)
        self.assertEqual(img.format, "WEBP")
        self.assertLessEqual(max(img.size), 1200)

    def test_fichier_invalide(self):
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile
        with self.assertRaises(ValidationError):
            preparer_image(SimpleUploadedFile("a.png", b"xxx", content_type="image/png"))


class SeoTests(TestCase):
    def setUp(self):
        self.vendeur = creer_membre()
        self.annonce = creer_annonce(self.vendeur)

    def test_slug_contient_titre_et_ville(self):
        self.assertEqual(self.annonce.slug, "atlas-danatomie-netter-bamako")
        self.assertEqual(self.annonce.get_absolute_url(), f"/annonces/atlas-danatomie-netter-bamako-{self.annonce.pk}/")

    def test_mauvais_slug_redirige_en_301_vers_l_url_canonique(self):
        r = self.client.get(f"/annonces/mauvais-slug-{self.annonce.pk}/")
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r["Location"], self.annonce.get_absolute_url())

    def test_detail_a_titre_description_canonical_et_jsonld(self):
        r = self.client.get(self.annonce.get_absolute_url())
        self.assertContains(r, "<title>Atlas d&#x27;anatomie Netter — 15 000 FCFA | Occasion à Bamako | Ocabif</title>", html=False)
        self.assertContains(r, 'rel="canonical"')
        self.assertContains(r, '"@type": "Product"')
        self.assertContains(r, '"priceCurrency": "XOF"')
        self.assertContains(r, "https://schema.org/InStock")
        self.assertContains(r, "BreadcrumbList")

    def test_annonce_vendue_reste_en_ligne_avec_bandeau(self):
        Annonce.objects.filter(pk=self.annonce.pk).update(statut=Annonce.VENDUE)
        r = self.client.get(self.annonce.get_absolute_url())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Cet objet est vendu")
        self.assertContains(r, "https://schema.org/SoldOut")

    def test_brouillon_invisible_sauf_proprietaire(self):
        brouillon = creer_annonce(self.vendeur, "Brouillon secret", statut=Annonce.BROUILLON)
        self.assertEqual(self.client.get(brouillon.get_absolute_url()).status_code, 404)
        self.client.force_login(creer_membre())
        self.assertEqual(self.client.get(brouillon.get_absolute_url()).status_code, 404)
        self.client.force_login(self.vendeur)
        self.assertEqual(self.client.get(brouillon.get_absolute_url()).status_code, 200)

    def test_sitemap_ne_liste_que_les_annonces_en_ligne(self):
        creer_annonce(self.vendeur, "Brouillon invisible", statut=Annonce.BROUILLON)
        corps = self.client.get("/sitemap.xml").content.decode()
        self.assertIn(self.annonce.slug, corps)
        self.assertNotIn("brouillon-invisible", corps)
        self.assertIn("/categorie/", corps)

    def test_robots_txt(self):
        r = self.client.get("/robots.txt")
        self.assertContains(r, "Sitemap:")
        self.assertContains(r, "Disallow: /messages/")

    def test_flux_atom_des_annonces_publiees(self):
        r = self.client.get("/annonces/flux.xml")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Atlas d'anatomie Netter")
        creer_annonce(self.vendeur, "Brouillon invisible", statut=Annonce.BROUILLON)
        corps = self.client.get("/annonces/flux.xml").content.decode()
        self.assertNotIn("Brouillon invisible", corps)

    def test_le_flux_est_declare_dans_le_head(self):
        self.assertContains(self.client.get("/annonces/"), 'type="application/atom+xml"')

    def test_liste_a_un_jsonld_itemlist(self):
        r = self.client.get("/annonces/")
        self.assertContains(r, '"@type": "ItemList"')
        self.assertContains(r, '"@type": "ListItem"')

    def test_accueil_declare_le_site_et_l_organisation(self):
        r = self.client.get("/")
        self.assertContains(r, '"@type": "WebSite"')
        self.assertContains(r, '"@type": "Organization"')

    def test_llms_txt_decrit_le_site_sans_pages_privees(self):
        r = self.client.get("/llms.txt")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "text/plain; charset=utf-8")
        corps = r.content.decode()
        self.assertIn("# Ocabif", corps)
        self.assertIn("/annonces/", corps)
        self.assertIn("/je-cherche/", corps)
        self.assertIn("/a-propos/", corps)
        for prive in ("/admin/", "/messages/", "/compte/"):
            self.assertNotIn(f"]({prive}", corps)

    def test_robots_txt_mentionne_llms_et_autorise_les_ia(self):
        corps = self.client.get("/robots.txt").content.decode()
        self.assertIn("/llms.txt", corps)
        self.assertIn("Allow: /", corps)

    def test_sitemap_exclut_les_categories_vides(self):
        Categorie.objects.create(nom="Catégorie vide", slug="categorie-vide")
        corps = self.client.get("/sitemap.xml").content.decode()
        self.assertNotIn("/categorie/categorie-vide/", corps)
        self.assertIn("/categorie/", corps)

    def test_faq_indexable_avec_jsonld_et_sitemap(self):
        r = self.client.get("/faq/")
        self.assertContains(r, 'content="index,follow"')
        self.assertContains(r, '"@type": "FAQPage"')
        self.assertContains(r, "Ocabif ne prend aucune commission")
        self.assertContains(self.client.get("/sitemap.xml"), "/faq/")

    def test_faq_explique_paiement_sans_sequestre_et_litiges(self):
        r = self.client.get("/faq/")
        self.assertContains(r, "séquestre")
        self.assertContains(r, "litige")

    def test_llms_txt_donne_le_flux_et_le_telephone(self):
        corps = self.client.get("/llms.txt").content.decode()
        self.assertIn("Flux des nouvelles annonces", corps)
        self.assertIn("+223 69 54 93 91", corps)

    def test_accueil_declare_le_contact_de_l_organisation(self):
        r = self.client.get("/")
        self.assertContains(r, '"contactPoint"')
        self.assertContains(r, "afletounoudouprince5@gmail.com")

    def test_a_propos_indexable_et_listee_au_sitemap(self):
        r = self.client.get("/a-propos/")
        self.assertContains(r, 'content="index,follow"')
        self.assertContains(r, "membres vérifiés")
        self.assertContains(self.client.get("/sitemap.xml"), "/a-propos/")

    def test_lien_a_propos_dans_le_pied_de_page(self):
        self.assertContains(self.client.get("/"), 'href="/a-propos/"')

    def test_mentions_legales_indexable_avec_hebergeur_et_sitemap(self):
        r = self.client.get("/mentions-legales/")
        self.assertContains(r, 'content="index,follow"')
        self.assertContains(r, "Render")
        self.assertContains(r, "afletounoudouprince5@gmail.com")
        self.assertContains(self.client.get("/sitemap.xml"), "/mentions-legales/")

    def test_lien_mentions_legales_dans_le_pied_de_page(self):
        self.assertContains(self.client.get("/"), 'href="/mentions-legales/"')

    def test_balise_verification_google_absente_sans_variable_et_presente_sinon(self):
        r = self.client.get("/")
        self.assertNotContains(r, "google-site-verification")
        with override_settings(GOOGLE_SITE_VERIFICATION="code-test-123"):
            r = self.client.get("/")
            self.assertContains(r, '<meta name="google-site-verification" content="code-test-123">')

    def test_pages_privees_noindex_par_en_tete(self):
        self.client.force_login(self.vendeur)
        for url in ("/messages/", "/compte/", "/mes-annonces/"):
            self.assertEqual(self.client.get(url)["X-Robots-Tag"], "noindex, nofollow", url)
        self.assertNotIn("X-Robots-Tag", self.client.get("/annonces/"))

    def test_liste_filtree_noindex_et_categorie_indexable(self):
        self.assertContains(self.client.get("/annonces/"), 'content="index,follow"')
        self.assertContains(self.client.get("/annonces/?q=atlas"), 'content="noindex,follow"')
        cat = self.annonce.categorie
        r = self.client.get(cat.get_absolute_url())
        self.assertContains(r, f"{cat.nom} d&#x27;occasion")
        self.assertContains(r, 'content="index,follow"')

    def test_recherche_et_filtres(self):
        creer_annonce(self.vendeur, "Stéthoscope Littmann", prix=40000)
        r = self.client.get("/annonces/?q=stéthoscope")
        self.assertContains(r, "Stéthoscope Littmann")
        self.assertNotContains(r, "Atlas d&#x27;anatomie")
        r = self.client.get("/annonces/?prix_max=20000")
        self.assertContains(r, "Atlas")
        self.assertNotContains(r, "Littmann")

    def test_accueil_et_404(self):
        self.assertContains(self.client.get("/"), "WebSite")
        self.assertEqual(self.client.get("/annonces/inexistant-999999/").status_code, 404)


@override_settings(MEDIA_ROOT=MEDIA)
class PublicationTests(TestCase):
    def setUp(self):
        Categorie.objects.get_or_create(slug="livres", defaults={"nom": "Livres"})

    def donnees(self, **extra):
        cat = Categorie.objects.first()
        base = {"titre": "Blouse blanche taille M", "categorie": cat.pk, "description": "Portée une seule année, très propre.",
                "prix": 5000, "etat": "tres_bon", **donnees_lieu(), "action": "publier"}
        base.update(extra)
        return base

    def test_membre_verifie_avec_photo_publie(self):
        u = creer_membre()
        self.client.force_login(u)
        r = self.client.post(reverse("annonces:creer"), {**self.donnees(), "photos": [image_test("a.png"), image_test("b.png")]})
        annonce = Annonce.objects.get(titre="Blouse blanche taille M")
        self.assertRedirects(r, reverse("annonces:publiee", args=[annonce.pk]))
        self.assertEqual(annonce.statut, Annonce.PUBLIEE)
        self.assertEqual(annonce.photos.count(), 2)
        self.assertTrue(annonce.photos.first().image.name.endswith(".webp"))

    def test_membre_provisoire_peut_publier_pendant_le_delai(self):
        u = creer_membre(verifie=False)  # téléphone non confirmé, dans le délai provisoire
        self.client.force_login(u)
        self.client.post(reverse("annonces:creer"), {**self.donnees(), "photos": [image_test()]})
        self.assertEqual(Annonce.objects.get(titre="Blouse blanche taille M").statut, Annonce.PUBLIEE)

    def test_delai_provisoire_expire_bloque_la_publication(self):
        from django.utils import timezone
        from comptes.models import Profil
        u = creer_membre(verifie=False)
        Profil.objects.filter(pk=u.profil.pk).update(date_inscription=timezone.now() - timedelta(hours=49))
        self.client.force_login(u)
        self.client.post(reverse("annonces:creer"), {**self.donnees(), "photos": [image_test()]})
        self.assertEqual(Annonce.objects.get(titre="Blouse blanche taille M").statut, Annonce.BROUILLON)

    def test_publier_sans_photo_reste_brouillon(self):
        self.client.force_login(creer_membre())
        self.client.post(reverse("annonces:creer"), self.donnees())
        self.assertEqual(Annonce.objects.get(titre="Blouse blanche taille M").statut, Annonce.BROUILLON)

    def test_maximum_cinq_photos(self):
        self.client.force_login(creer_membre())
        r = self.client.post(reverse("annonces:creer"), {**self.donnees(), "photos": [image_test(f"{i}.png") for i in range(6)]})
        self.assertContains(r, "5 photos maximum")
        self.assertFalse(Annonce.objects.exists())

    def test_on_ne_modifie_pas_l_annonce_d_un_autre(self):
        annonce = creer_annonce(creer_membre())
        self.client.force_login(creer_membre())
        self.assertEqual(self.client.get(reverse("annonces:modifier", args=[annonce.pk])).status_code, 404)

    def test_depublier_ferme_les_conversations(self):
        from messagerie.models import Conversation
        vendeur, acheteur = creer_membre(), creer_membre()
        annonce = creer_annonce(vendeur)
        Conversation.objects.create(annonce=annonce, acheteur=acheteur)
        self.client.force_login(vendeur)
        self.client.post(reverse("annonces:depublier", args=[annonce.pk]))
        annonce.refresh_from_db()
        self.assertEqual(annonce.statut, Annonce.BROUILLON)
        self.assertEqual(annonce.conversations.get().statut, "fermee")

    def test_suppression_reservee_aux_brouillons(self):
        vendeur = creer_membre()
        publiee = creer_annonce(vendeur)
        brouillon = creer_annonce(vendeur, "À jeter", statut=Annonce.BROUILLON)
        self.client.force_login(vendeur)
        self.assertEqual(self.client.post(reverse("annonces:supprimer", args=[publiee.pk])).status_code, 404)
        self.client.post(reverse("annonces:supprimer", args=[brouillon.pk]))
        self.assertFalse(Annonce.objects.filter(pk=brouillon.pk).exists())


class PrefillLieuTests(TestCase):
    """Le formulaire d'annonce reprend le lieu du membre sans le ressaisir."""

    def test_prerempli_depuis_le_profil(self):
        u = creer_membre()
        self.client.force_login(u)
        form = self.client.get("/annonces/nouvelle/").context["form"]
        self.assertEqual(form["pays"].value(), "ML")
        self.assertEqual(form["ville"].value(), str(u.profil.ville_id))
        self.assertEqual(form["quartier"].value(), str(u.profil.quartier_id))

    def test_secours_derniere_annonce_si_profil_sans_ville(self):
        u = creer_membre()
        u.profil.pays = None
        u.profil.ville = None
        u.profil.quartier = None
        u.profil.save()
        ville, quartier = bamako()
        creer_annonce(u, "Ancienne annonce", ville=ville, quartier=quartier)
        self.client.force_login(u)
        form = self.client.get("/annonces/nouvelle/").context["form"]
        self.assertEqual(form["pays"].value(), "ML")
        self.assertEqual(form["ville"].value(), str(ville.pk))
        self.assertEqual(form["quartier"].value(), str(quartier.pk))


class PublicationExpressTests(TestCase):
    """Formulaire express : photos, titre, prix, catégorie en boutons, puis détails facultatifs."""

    def setUp(self):
        Categorie.objects.get_or_create(slug="livres", defaults={"nom": "Livres"})

    def donnees(self, **extra):
        cat = Categorie.objects.first()
        base = {"titre": "Blouse blanche taille M", "categorie": cat.pk,
                "prix": 5000, **donnees_lieu(), "action": "publier"}
        base.update(extra)
        return base

    def test_formulaire_express_categories_en_boutons(self):
        self.client.force_login(creer_membre())
        r = self.client.get(reverse("annonces:creer"))
        self.assertContains(r, 'type="radio" name="categorie"')
        self.assertContains(r, "grille-categories")
        self.assertContains(r, "Ajouter des détails")
        self.assertContains(r, "data-express")

    def test_details_ouverts_si_erreur_sur_les_details(self):
        self.client.force_login(creer_membre())
        r = self.client.post(reverse("annonces:creer"), {**self.donnees(), "description": "court"})
        self.assertContains(r, '<details class="details-express" open>')
        self.assertContains(r, "15 caractères minimum")

    def test_description_facultative_generee_du_titre_etat_ville(self):
        u = creer_membre()
        self.client.force_login(u)
        self.client.post(reverse("annonces:creer"), {**self.donnees(), "photos": [image_test()]})
        annonce = Annonce.objects.get(titre="Blouse blanche taille M")
        self.assertEqual(annonce.statut, Annonce.PUBLIEE)
        self.assertIn("Blouse blanche taille M", annonce.description)
        self.assertIn("bon état", annonce.description)
        self.assertIn("Bamako", annonce.description)

    def test_description_facultative_generee_avec_etat_choisi(self):
        u = creer_membre()
        self.client.force_login(u)
        self.client.post(reverse("annonces:creer"), {**self.donnees(etat="neuf"), "photos": [image_test()]})
        annonce = Annonce.objects.get(titre="Blouse blanche taille M")
        self.assertIn("neuf", annonce.description)

    def test_longueurs_minimales_validees_par_le_navigateur(self):
        self.client.force_login(creer_membre())
        r = self.client.get(reverse("annonces:creer"))
        self.assertContains(r, 'minlength="5"')
        self.assertContains(r, 'minlength="15"')

    def test_bouton_publier_apres_details_et_lieu_avec_brouillon(self):
        self.client.force_login(creer_membre())
        r = self.client.get(reverse("annonces:creer"))
        contenu = r.content.decode()
        publier = contenu.index('value="publier"')
        self.assertGreater(publier, contenu.index("Ajouter des détails"))
        self.assertGreater(publier, contenu.index("lieu-replie"))
        self.assertLess(publier, contenu.index('value="brouillon"'))
        self.assertEqual(contenu.count('<div class="actions">'), 1)

    def test_le_js_redimensionne_les_photos_avant_envoi(self):
        from pathlib import Path
        from django.conf import settings
        js = (Path(settings.BASE_DIR) / "static" / "js" / "ocabif.js").read_text()
        self.assertIn("COTE_MAX = 1600", js)
        self.assertIn('"image/jpeg"', js)
        self.assertIn("imageOrientation", js)
        self.assertIn("DataTransfer", js)

    def test_lieu_predefini_sur_une_ligne_avec_modifier(self):
        self.client.force_login(creer_membre())
        r = self.client.get(reverse("annonces:creer"))
        self.assertContains(r, "Badalabougou, Bamako")
        self.assertContains(r, "— Modifier")

    def test_champs_lieu_visibles_sans_lieu_connu(self):
        u = creer_membre()
        p = u.profil
        p.pays = None
        p.ville = None
        p.quartier = None
        p.save()
        self.client.force_login(u)
        r = self.client.get(reverse("annonces:creer"))
        self.assertNotContains(r, "— Modifier")
        self.assertNotContains(r, "lieu-replie")

    def test_champs_lieu_visibles_si_lieu_incoherent(self):
        u = creer_membre()
        self.client.force_login(u)
        r = self.client.post(reverse("annonces:creer"), {**self.donnees(), "ville": "999999"})
        self.assertContains(r, "Choisissez votre ville")
        self.assertNotContains(r, "lieu-replie")

    def test_message_delai_provisoire_issu_du_reglage(self):
        from django.utils import timezone
        from comptes.models import Profil
        with override_settings(VERIF_PROVISOIRE_H=7):
            u = creer_membre(verifie=False)
            Profil.objects.filter(pk=u.profil.pk).update(date_inscription=timezone.now() - timedelta(hours=8))
            self.client.force_login(u)
            r = self.client.post(reverse("annonces:creer"), {**self.donnees(), "photos": [image_test()]}, follow=True)
            self.assertContains(r, "Le délai de 7 h est écoulé")

    def test_page_formulaire_affiche_le_delai_du_reglage(self):
        from django.utils import timezone
        from comptes.models import Profil
        u = creer_membre(verifie=False)
        with override_settings(VERIF_PROVISOIRE_H=9):
            Profil.objects.filter(pk=u.profil.pk).update(date_inscription=timezone.now() - timedelta(hours=10))
            self.client.force_login(u)
            r = self.client.get(reverse("annonces:creer"))
            self.assertContains(r, "délai de 9 h après l'inscription")
