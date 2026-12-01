from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from annonces.models import Annonce
from comptes import moderation
from comptes.testutils import creer_annonce, creer_membre
from messagerie.models import Conversation

from . import services
from .models import Avis, Vente


class VenteTests(TestCase):
    def setUp(self):
        self.vendeur = creer_membre()
        self.a1, self.a2, self.a3 = creer_membre(), creer_membre(), creer_membre()
        self.annonce = creer_annonce(self.vendeur)
        for acheteur in (self.a1, self.a2, self.a3):
            Conversation.objects.create(annonce=self.annonce, acheteur=acheteur)

    def test_vente_atomique_ferme_les_autres_conversations(self):
        vente = services.enregistrer_vente(self.annonce, self.a1)
        self.annonce.refresh_from_db()
        self.assertEqual(self.annonce.statut, Annonce.VENDUE)
        self.assertEqual(vente.acheteur, self.a1)
        statuts = {c.acheteur_id: c.statut for c in Conversation.objects.all()}
        self.assertEqual(statuts, {self.a1.pk: "ouverte", self.a2.pk: "fermee", self.a3.pk: "fermee"})
        fermee = Conversation.objects.get(acheteur=self.a2)
        self.assertEqual(fermee.motif_fermeture, Conversation.MOTIF_VENDU)
        self.assertIn("vendu", fermee.messages.last().texte)

    def test_acheteur_sans_discussion_refuse_et_rien_ne_change(self):
        etranger = creer_membre()
        with self.assertRaises(services.ErreurVente):
            services.enregistrer_vente(self.annonce, etranger)
        self.annonce.refresh_from_db()
        self.assertEqual(self.annonce.statut, Annonce.PUBLIEE)
        self.assertFalse(Vente.objects.exists())

    def test_on_ne_vend_pas_deux_fois(self):
        services.enregistrer_vente(self.annonce, self.a1)
        with self.assertRaises(services.ErreurVente):
            services.enregistrer_vente(self.annonce, self.a2)

    def test_vendu_ailleurs_ferme_tout_sans_vente(self):
        services.vendre_ailleurs(self.annonce)
        self.annonce.refresh_from_db()
        self.assertEqual(self.annonce.statut, Annonce.VENDUE)
        self.assertFalse(Vente.objects.exists())
        self.assertFalse(Conversation.objects.filter(statut="ouverte").exists())

    def test_annulation_remet_en_ligne_sans_rouvrir_automatiquement(self):
        services.enregistrer_vente(self.annonce, self.a1)
        services.annuler_vente(self.annonce)
        self.annonce.refresh_from_db()
        self.assertEqual(self.annonce.statut, Annonce.PUBLIEE)
        self.assertTrue(Vente.objects.get().annulee)
        conv2 = Conversation.objects.get(acheteur=self.a2)
        self.assertEqual(conv2.statut, "fermee")
        self.assertIn("de nouveau disponible", conv2.messages.last().texte)
        # l'acheteur choisit lui-même de reprendre la discussion
        self.client.force_login(self.a2)
        self.client.post(reverse("messagerie:rouvrir", args=[conv2.pk]))
        conv2.refresh_from_db()
        self.assertEqual(conv2.statut, "ouverte")
        # une nouvelle vente est possible après annulation
        services.enregistrer_vente(self.annonce, self.a3)
        self.assertEqual(Vente.objects.filter(annulee=False).count(), 1)

    def test_vue_vendu_choisit_l_acheteur(self):
        self.client.force_login(self.vendeur)
        r = self.client.post(reverse("annonces:vendu", args=[self.annonce.pk]), {"acheteur": str(self.a2.pk)})
        self.assertRedirects(r, reverse("annonces:vente_ok", args=[self.annonce.pk]))
        self.assertEqual(Vente.objects.get().acheteur, self.a2)

    def test_un_autre_membre_ne_peut_pas_marquer_vendu(self):
        self.client.force_login(self.a1)
        self.assertEqual(self.client.post(reverse("annonces:vendu", args=[self.annonce.pk]), {"acheteur": "ailleurs"}).status_code, 404)


class AvisTests(TestCase):
    def setUp(self):
        self.vendeur, self.acheteur = creer_membre(), creer_membre()
        annonce = creer_annonce(self.vendeur)
        Conversation.objects.create(annonce=annonce, acheteur=self.acheteur)
        self.vente = services.enregistrer_vente(annonce, self.acheteur)

    def test_avis_cache_tant_que_l_autre_n_a_pas_note(self):
        avis = services.creer_avis(self.vente, self.acheteur, 5, "Super vendeur")
        self.assertFalse(avis.visible)
        self.assertEqual(services.stats_utilisateur(self.vendeur), (None, 0))
        self.client.force_login(self.vendeur)
        self.assertNotContains(self.client.get(reverse("comptes:profil_public", args=[self.vendeur.pk])), "Super vendeur")

    def test_revelation_simultanee_quand_les_deux_ont_note(self):
        services.creer_avis(self.vente, self.acheteur, 5, "Super vendeur")
        services.creer_avis(self.vente, self.vendeur, 2, "Acheteur en retard")
        self.assertEqual(Avis.objects.filter(visible=True).count(), 2)
        moyenne, nombre = services.stats_utilisateur(self.vendeur)
        self.assertEqual((moyenne, nombre), (5, 1))
        self.assertEqual(services.stats_utilisateur(self.acheteur), (2, 1))

    def test_revelation_apres_7_jours(self):
        avis = services.creer_avis(self.vente, self.acheteur, 4)
        self.assertEqual(services.reveler_avis_echus(), 0)
        Avis.objects.update(date_revelation=timezone.now() - timedelta(minutes=1))
        out = StringIO()
        call_command("reveler_avis", stdout=out)
        self.assertIn("1 avis révélé", out.getvalue())
        avis.refresh_from_db()
        self.assertTrue(avis.visible)

    def test_avis_tardif_visible_tout_de_suite_si_l_autre_est_deja_public(self):
        services.creer_avis(self.vente, self.acheteur, 4)
        Avis.objects.update(visible=True)
        tardif = services.creer_avis(self.vente, self.vendeur, 3)
        self.assertTrue(tardif.visible)

    def test_un_seul_avis_par_personne_et_vente(self):
        services.creer_avis(self.vente, self.acheteur, 5)
        with self.assertRaises(services.ErreurVente):
            services.creer_avis(self.vente, self.acheteur, 1)

    def test_un_tiers_ne_peut_pas_noter(self):
        with self.assertRaises(services.ErreurVente):
            services.creer_avis(self.vente, creer_membre(), 1)

    def test_vente_annulee_ou_trop_ancienne_non_notable(self):
        Vente.objects.update(date=timezone.now() - timedelta(days=31))
        self.vente.refresh_from_db()
        self.assertFalse(services.peut_noter(self.vente, self.acheteur))
        Vente.objects.update(date=timezone.now(), annulee=True)
        self.vente.refresh_from_db()
        self.assertFalse(services.peut_noter(self.vente, self.acheteur))

    def test_avis_masque_ou_vente_annulee_exclus_de_la_note(self):
        services.creer_avis(self.vente, self.acheteur, 1)
        services.creer_avis(self.vente, self.vendeur, 5)
        self.assertEqual(services.stats_utilisateur(self.vendeur)[1], 1)
        Avis.objects.filter(cible=self.vendeur).update(masque=True)
        self.assertEqual(services.stats_utilisateur(self.vendeur), (None, 0))

    def test_vue_noter(self):
        self.client.force_login(self.acheteur)
        url = reverse("avis:noter", args=[self.vente.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"etoiles": "4", "commentaire": "Rapide et sympa"})
        self.assertEqual(Avis.objects.get().etoiles, 4)
        self.assertEqual(self.client.get(url).status_code, 302)  # déjà noté
        self.client.force_login(creer_membre())
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_etoiles_hors_limites_refusees(self):
        self.client.force_login(self.acheteur)
        self.client.post(reverse("avis:noter", args=[self.vente.pk]), {"etoiles": "9"})
        self.assertFalse(Avis.objects.exists())


class AlertesTests(TestCase):
    def _noter(self, cible, etoiles, n):
        for _ in range(n):
            vendeur, acheteur = (cible, creer_membre())
            annonce = creer_annonce(vendeur)
            Conversation.objects.create(annonce=annonce, acheteur=acheteur)
            vente = services.enregistrer_vente(annonce, acheteur)
            services.creer_avis(vente, acheteur, etoiles)
            services.creer_avis(vente, vendeur, 5)

    def test_moyenne_basse_apres_5_avis_declenche_une_alerte(self):
        mauvais = creer_membre()
        self._noter(mauvais, 1, 5)
        alertes = moderation.utilisateurs_a_surveiller()
        self.assertEqual([a["utilisateur"].pk for a in alertes], [mauvais.pk])
        self.assertIn("moyenne 1.0/5 sur 5 avis", alertes[0]["raisons"][0])

    def test_pas_d_alerte_avec_trop_peu_d_avis(self):
        self._noter(creer_membre(), 1, 4)
        self.assertEqual(moderation.utilisateurs_a_surveiller(), [])

    def test_trois_signalements_distincts_declenchent_une_alerte_sans_suspension_automatique(self):
        from comptes.models import Signalement
        suspect = creer_membre()
        annonce = creer_annonce(suspect)
        for _ in range(3):
            Signalement.objects.create(auteur=creer_membre(), annonce=annonce, motif="arnaque")
        alertes = moderation.utilisateurs_a_surveiller()
        self.assertEqual(len(alertes), 1)
        suspect.profil.refresh_from_db()
        self.assertFalse(suspect.profil.suspendu, "l'humain décide : jamais de suspension automatique")

    def test_les_signalements_d_une_meme_personne_comptent_une_fois(self):
        from comptes.models import Signalement
        suspect = creer_membre()
        rapporteur = creer_membre()
        for _ in range(3):
            Signalement.objects.create(auteur=rapporteur, utilisateur=suspect, motif="spam")
        self.assertEqual(moderation.utilisateurs_a_surveiller(), [])

    def test_pages_de_gestion_reservees_au_staff(self):
        membre = creer_membre()
        staff = creer_membre(staff=True)
        for nom in ("gestion", "gestion_validations", "gestion_signalements", "gestion_alertes"):
            self.client.force_login(membre)
            self.assertEqual(self.client.get(reverse(f"comptes:{nom}")).status_code, 302, nom)
            self.client.force_login(staff)
            self.assertEqual(self.client.get(reverse(f"comptes:{nom}")).status_code, 200, nom)
