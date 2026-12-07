import io
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.utils.html import escape
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from annonces.models import Annonce, Categorie
from comptes.models import Signalement
from comptes.moderation import lever_suspension, suspendre_compte
from comptes.testutils import bamako, creer_annonce, creer_demande, creer_membre, donnees_lieu, image_test
from messagerie.models import Conversation, Message

from .models import Demande, Proposition, demandes_pour_annonce


class ModeleTests(TestCase):
    def test_expiration_et_relance(self):
        d = creer_demande(creer_membre())
        self.assertTrue(d.est_active)
        Demande.objects.filter(pk=d.pk).update(expire_le=timezone.now() - timedelta(days=1))
        d.refresh_from_db()
        self.assertTrue(d.est_expiree)
        self.assertFalse(Demande.objects.actives().filter(pk=d.pk).exists())
        d.relancer()
        self.assertTrue(d.est_active)

    def test_slug_et_url_canonique(self):
        d = creer_demande(creer_membre(), "Blouse blanche taille M")
        self.assertIn("blouse-blanche-taille-m-bamako", d.get_absolute_url())
        r = self.client.get(f"/je-cherche/mauvais-slug-{d.pk}/")
        self.assertRedirects(r, d.get_absolute_url(), status_code=301, fetch_redirect_response=False)

    def test_correspondance_avec_une_annonce(self):
        vendeur, demandeur = creer_membre(), creer_membre()
        annonce = creer_annonce(vendeur, "Atlas d'anatomie Netter 7e édition")
        proche = creer_demande(demandeur, "Atlas Netter anatomie")
        creer_demande(vendeur, "Atlas Netter du vendeur")  # propre recherche : exclue
        self.assertEqual(demandes_pour_annonce(annonce), [proche])


class PublicationTests(TestCase):
    def setUp(self):
        self.donnees = {"titre": "Blouse blanche taille M", "description": "Propre, manches longues.", "budget_max": "5000", **donnees_lieu()}
        self.cat = Categorie.objects.create(nom="Vêtements", slug="vetements")
        self.u = creer_membre()
        self.client.force_login(self.u)

    def test_creation_par_membre_verifie(self):
        r = self.client.post(reverse("demandes:creer"), {**self.donnees, "categorie": self.cat.pk})
        d = Demande.objects.get()
        self.assertRedirects(r, reverse("demandes:publiee", args=[d.pk]))
        self.assertEqual((d.auteur, d.statut), (self.u, Demande.ACTIVE))
        self.assertGreater(d.expire_le, timezone.now() + timedelta(days=50))
        self.assertContains(self.client.get(reverse("demandes:publiee", args=[d.pk])), "wa.me")

    def test_membre_provisoire_peut_publier_une_recherche(self):
        self.client.force_login(creer_membre(verifie=False))
        r = self.client.post(reverse("demandes:creer"), {**self.donnees, "categorie": self.cat.pk})
        d = Demande.objects.get()
        self.assertRedirects(r, reverse("demandes:publiee", args=[d.pk]))

    def test_delai_provisoire_expire_redirige(self):
        from django.utils import timezone
        from comptes.models import Profil
        u = creer_membre(verifie=False)
        Profil.objects.filter(pk=u.profil.pk).update(date_inscription=timezone.now() - timedelta(hours=49))
        self.client.force_login(u)
        r = self.client.post(reverse("demandes:creer"), {**self.donnees, "categorie": self.cat.pk})
        self.assertRedirects(r, reverse("comptes:verification"))
        self.assertEqual(Demande.objects.count(), 0)

    def test_titre_court_refuse(self):
        r = self.client.post(reverse("demandes:creer"), {**self.donnees, "titre": "ab", "categorie": self.cat.pk})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Demande.objects.count(), 0)

    @override_settings(DEMANDES_ACTIVES_MAX=2)
    def test_plafond_de_recherches_en_cours(self):
        creer_demande(self.u, "Premier objet"), creer_demande(self.u, "Deuxième objet")
        r = self.client.post(reverse("demandes:creer"), {**self.donnees, "categorie": self.cat.pk})
        self.assertRedirects(r, reverse("demandes:mes_demandes"))
        self.assertEqual(Demande.objects.count(), 2)

    def test_prerempli_depuis_une_recherche_vide(self):
        r = self.client.get(reverse("demandes:creer") + "?titre=stéthoscope")
        self.assertContains(r, 'value="stéthoscope"')

    def test_trouvee_relancer_supprimer_reserves_a_l_auteur(self):
        d = creer_demande(self.u)
        autre = creer_membre()
        self.client.force_login(autre)
        for nom in ("trouvee", "relancer", "supprimer"):
            self.assertEqual(self.client.post(reverse(f"demandes:{nom}", args=[d.pk])).status_code, 404)
        self.client.force_login(self.u)
        self.client.post(reverse("demandes:trouvee", args=[d.pk]))
        d.refresh_from_db()
        self.assertEqual(d.statut, Demande.TROUVEE)
        self.client.post(reverse("demandes:relancer", args=[d.pk]))
        d.refresh_from_db()
        self.assertTrue(d.est_active)
        self.client.post(reverse("demandes:supprimer", args=[d.pk]))
        self.assertEqual(Demande.objects.count(), 0)


class PagesPubliquesTests(TestCase):
    def setUp(self):
        self.d = creer_demande(creer_membre())

    def test_liste_et_detail_publics_et_indexables(self):
        r = self.client.get(reverse("demandes:liste"))
        self.assertContains(r, escape(self.d.titre))
        self.assertContains(r, 'content="index,follow"')
        self.assertContains(r, '"@type": "ItemList"')
        r = self.client.get(self.d.get_absolute_url())
        self.assertContains(r, "Je cherche : ")
        self.assertContains(r, f"/je-cherche/{self.d.pk}/apercu.jpg")  # og:image
        self.assertContains(r, 'content="index,follow"')
        self.assertEqual(r.get("X-Ocabif-Hors-Ligne"), "1")  # lisible hors ligne (PWA)

    def test_filtres_en_noindex(self):
        self.assertContains(self.client.get(reverse("demandes:liste") + "?q=atlas"), 'content="noindex,follow"')

    def test_recherche_par_mot(self):
        creer_demande(creer_membre(), "Stéthoscope Littmann")
        r = self.client.get(reverse("demandes:liste") + "?q=littmann")
        self.assertContains(r, "Stéthoscope Littmann")
        self.assertNotContains(r, "Atlas d&#x27;anatomie Netter")

    def test_expiree_ou_trouvee_n_est_plus_listee_et_passe_en_noindex(self):
        Demande.objects.filter(pk=self.d.pk).update(statut=Demande.TROUVEE)
        self.assertNotContains(self.client.get(reverse("demandes:liste")), escape(self.d.titre))
        self.assertContains(self.client.get(self.d.get_absolute_url()), 'content="noindex,follow"')

    def test_sitemap_et_accueil(self):
        self.assertContains(self.client.get("/sitemap.xml"), self.d.get_absolute_url())
        self.assertContains(self.client.get("/"), "Ils cherchent")
        Demande.objects.filter(pk=self.d.pk).update(statut=Demande.TROUVEE)
        self.assertNotContains(self.client.get("/sitemap.xml"), self.d.get_absolute_url())

    def test_pages_privees_en_noindex(self):
        creer = self.client.get(reverse("demandes:creer"))
        self.assertEqual(creer.status_code, 302)
        self.client.force_login(creer_membre())
        r = self.client.get(reverse("demandes:mes_demandes"))
        self.assertIn("noindex", r["X-Robots-Tag"])
        self.assertIsNone(r.get("X-Ocabif-Hors-Ligne"))


class PropositionTests(TestCase):
    def setUp(self):
        self.demandeur, self.vendeur = creer_membre(), creer_membre()
        self.demande = creer_demande(self.demandeur)
        self.annonce = creer_annonce(self.vendeur, "Atlas Netter 7e édition")
        self.client.force_login(self.vendeur)
        self.url = reverse("demandes:proposer", args=[self.demande.pk])

    def test_proposition_ouvre_une_discussion_avec_le_demandeur(self):
        mail.outbox.clear()
        r = self.client.post(self.url, {"annonce": self.annonce.pk, "texte": "Il est comme neuf."})
        conv = Conversation.objects.get()
        self.assertRedirects(r, conv.get_absolute_url())
        self.assertEqual((conv.annonce, conv.acheteur), (self.annonce, self.demandeur))
        message = Message.objects.get()
        self.assertEqual((message.expediteur, message.destinataire), (self.vendeur, self.demandeur))
        self.assertIn("votre recherche", message.texte)
        self.assertIn("Il est comme neuf.", message.texte)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(Proposition.objects.count(), 1)

    def test_pas_de_doublon(self):
        self.client.post(self.url, {"annonce": self.annonce.pk})
        self.client.post(self.url, {"annonce": self.annonce.pk})
        self.assertEqual(Proposition.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 1)

    def test_on_ne_propose_que_ses_annonces_publiees(self):
        autre = creer_annonce(creer_membre(), "Netter de quelqu'un d'autre")
        brouillon = creer_annonce(self.vendeur, "Brouillon", statut=Annonce.BROUILLON)
        for a in (autre, brouillon):
            self.client.post(self.url, {"annonce": a.pk})
        self.assertEqual(Proposition.objects.count(), 0)
        self.assertEqual(Conversation.objects.count(), 0)

    def test_on_ne_repond_pas_a_sa_propre_recherche(self):
        self.client.force_login(self.demandeur)
        mon_annonce = creer_annonce(self.demandeur, "Mon propre atlas")
        self.client.post(self.url, {"annonce": mon_annonce.pk})
        self.assertEqual(Proposition.objects.count(), 0)

    def test_recherche_terminee_ou_membre_non_verifie(self):
        Demande.objects.filter(pk=self.demande.pk).update(statut=Demande.TROUVEE)
        self.client.post(self.url, {"annonce": self.annonce.pk})
        self.assertEqual(Proposition.objects.count(), 0)
        Demande.objects.filter(pk=self.demande.pk).update(statut=Demande.ACTIVE)
        self.client.force_login(creer_membre(verifie=False))
        self.assertEqual(self.client.post(self.url, {"annonce": self.annonce.pk}).status_code, 302)
        self.assertEqual(Proposition.objects.count(), 0)

    def test_la_page_propose_les_annonces_du_visiteur(self):
        r = self.client.get(self.demande.get_absolute_url())
        self.assertContains(r, "Proposer cet objet")
        self.assertContains(r, self.annonce.titre)
        self.client.post(self.url, {"annonce": self.annonce.pk})
        self.assertNotContains(self.client.get(self.demande.get_absolute_url()), "Proposer cet objet")

    def test_get_interdit(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_la_vente_marche_ensuite_comme_d_habitude(self):
        self.client.post(self.url, {"annonce": self.annonce.pk})
        r = self.client.post(reverse("annonces:vendu", args=[self.annonce.pk]), {"acheteur": self.demandeur.pk})
        self.annonce.refresh_from_db()
        self.assertEqual(self.annonce.statut, Annonce.VENDUE)


class ModerationTests(TestCase):
    def test_suspension_du_compte_met_les_recherches_en_pause(self):
        u = creer_membre()
        d = creer_demande(u)
        suspendre_compte(u, "test")
        d.refresh_from_db()
        self.assertEqual(d.statut, Demande.SUSPENDUE)
        self.assertEqual(self.client.get(d.get_absolute_url()).status_code, 404)
        lever_suspension(u)
        d.refresh_from_db()
        self.assertTrue(d.est_active)

    def test_signalement_et_suspension_par_l_equipe(self):
        auteur, rapporteur, staff = creer_membre(), creer_membre(), creer_membre(staff=True)
        d = creer_demande(auteur)
        self.client.force_login(rapporteur)
        r = self.client.post(reverse("comptes:signaler", args=["recherche", d.pk]), {"motif": "spam", "details": ""})
        s = Signalement.objects.get()
        self.assertEqual((s.demande, s.type_cible), (d, "recherche"))
        self.client.force_login(staff)
        self.assertContains(self.client.get(reverse("comptes:gestion_signalements")), "Suspendre la recherche")
        self.client.post(reverse("comptes:traiter_signalement", args=[s.pk]), {"decision": "masquer"})
        d.refresh_from_db()
        self.assertEqual(d.statut, Demande.SUSPENDUE)

    def test_on_ne_signale_pas_sa_propre_recherche(self):
        u = creer_membre()
        d = creer_demande(u)
        self.client.force_login(u)
        self.client.post(reverse("comptes:signaler", args=["recherche", d.pk]), {"motif": "spam"})
        self.assertEqual(Signalement.objects.count(), 0)


class ApercuTests(TestCase):
    def test_apercu_de_recherche_est_un_jpeg_1200x630(self):
        d = creer_demande(creer_membre(), "Atlas d'anatomie Netter, édition récente en bon état")
        r = self.client.get(f"/je-cherche/{d.pk}/apercu.jpg")
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertIn("max-age=3600", r["Cache-Control"])
        self.assertEqual(Image.open(io.BytesIO(r.content)).size, (1200, 630))

    def test_apercu_d_annonce_avec_et_sans_photo(self):
        from annonces.models import PhotoAnnonce
        annonce = creer_annonce(creer_membre())
        r = self.client.get(reverse("annonces:apercu", args=[annonce.pk]))
        self.assertEqual(Image.open(io.BytesIO(r.content)).size, (1200, 630))
        photo = PhotoAnnonce(annonce=annonce, ordre=0)
        photo.image.save("p.webp", image_test("p.png", (1600, 900)), save=True)
        r = self.client.get(reverse("annonces:apercu", args=[annonce.pk]))
        self.assertEqual(Image.open(io.BytesIO(r.content)).size, (1200, 630))
        self.assertContains(self.client.get(annonce.get_absolute_url()), f"/annonces/{annonce.pk}/apercu.jpg")

    def test_apercu_refuse_pour_brouillon_et_recherche_suspendue(self):
        brouillon = creer_annonce(creer_membre(), statut=Annonce.BROUILLON)
        self.assertEqual(self.client.get(reverse("annonces:apercu", args=[brouillon.pk])).status_code, 404)
        d = creer_demande(creer_membre())
        Demande.objects.filter(pk=d.pk).update(statut=Demande.SUSPENDUE)
        self.assertEqual(self.client.get(f"/je-cherche/{d.pk}/apercu.jpg").status_code, 404)

    def test_image_de_partage_par_defaut_sur_les_autres_pages(self):
        self.assertContains(self.client.get("/"), "og-default.png")


class PartageTests(TestCase):
    def test_boutons_de_partage_sur_une_annonce(self):
        annonce = creer_annonce(creer_membre())
        html = self.client.get(annonce.get_absolute_url()).content.decode()
        self.assertIn("https://wa.me/?text=", html)
        self.assertIn("t.me/share/url", html)
        self.assertIn("facebook.com/sharer", html)
        self.assertIn("data-copier", html)
        self.assertIn("utm_source%3Dwhatsapp", html)  # suivi des visites venues du partage
        self.assertIn(f'data-url="http', html)

    def test_pas_de_partage_pour_une_annonce_vendue(self):
        annonce = creer_annonce(creer_membre(), statut=Annonce.VENDUE)
        self.assertNotContains(self.client.get(annonce.get_absolute_url()), "data-partage")

    def test_page_succes_apres_publication_propose_le_partage(self):
        vendeur = creer_membre()
        annonce = creer_annonce(vendeur)
        self.client.force_login(vendeur)
        self.assertContains(self.client.get(reverse("annonces:publiee", args=[annonce.pk])), "wa.me")

    def test_recherches_correspondantes_proposees_au_vendeur(self):
        vendeur = creer_membre()
        creer_demande(creer_membre(), "Atlas Netter anatomie")
        annonce = creer_annonce(vendeur, "Atlas d'anatomie Netter 7e édition")
        self.client.force_login(vendeur)
        self.assertContains(self.client.get(reverse("annonces:publiee", args=[annonce.pk])), "cherchent peut-être votre objet")
        self.assertContains(self.client.get(annonce.get_absolute_url()), "cherche peut-être cet objet")

    def test_liste_vide_propose_de_publier_une_recherche(self):
        r = self.client.get(reverse("annonces:liste") + "?q=zzzintrouvable")
        self.assertContains(r, "Publier une recherche")
        self.assertContains(r, "titre=zzzintrouvable")


class PrefillLieuTests(TestCase):
    """Le formulaire « Je cherche » reprend le lieu du membre sans le ressaisir."""

    def test_secours_derniere_demande_si_profil_sans_ville(self):
        u = creer_membre()
        u.profil.pays = None
        u.profil.ville = None
        u.profil.quartier = None
        u.profil.save()
        ville, quartier = bamako()
        creer_demande(u, "Blouse blanche", ville=ville, quartier=quartier)
        self.client.force_login(u)
        form = self.client.get(reverse("demandes:creer")).context["form"]
        self.assertEqual(form["pays"].value(), "ML")
        self.assertEqual(form["ville"].value(), str(ville.pk))
        self.assertEqual(form["quartier"].value(), str(quartier.pk))
