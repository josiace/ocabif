"""Tests de la vérification provisoire (spécification « verif-provisoire », règles 1 à 9)."""
from datetime import timedelta

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from annonces.models import Annonce
from annonces.sitemaps import AnnoncesSitemap
from comptes.models import CodeVerification, Profil
from messagerie.models import Conversation, Message

from .testutils import creer_annonce, creer_membre, image_test

MOT_DE_PASSE = "motdepasse-solide-42"


def vieillir_inscription(profil, heures):
    """Rejoue une inscription passée (date_inscription est auto_now_add)."""
    Profil.objects.filter(pk=profil.pk).update(date_inscription=timezone.now() - timedelta(hours=heures))
    profil.refresh_from_db(fields=["date_inscription"])


class Regle1CodeValide24hTests(TestCase):
    def test_validite_24h_et_visibilite_staff(self):
        self.assertEqual(settings.CODE_TEL_VALIDITE_MIN, 1440)
        membre = creer_membre(verifie=False)
        code = CodeVerification.emettre(membre)
        self.assertIsNotNone(code)
        entree = CodeVerification.objects.get(utilisateur=membre, utilise=False)
        restant = entree.expire_le - timezone.now()
        self.assertTrue(timedelta(hours=23, minutes=55) < restant <= timedelta(hours=24))
        # Visible uniquement par le staff dans /gestion/telephones/ (lire_code_pour_equipe)
        self.assertEqual(entree.lire_code_pour_equipe(), code)


class Regle2ProvisoireTests(TestCase):
    def setUp(self):
        self.nouveau = creer_membre(email="nouveau@example.com", verifie=False, prenom="Moussa", nom="Traore")
        self.vendeur = creer_membre(email="vendeur@example.com")
        self.annonce = creer_annonce(self.vendeur)
        self.conversation = Conversation.objects.create(annonce=self.annonce, acheteur=self.nouveau)

    def test_droits_provisoires(self):
        p = self.nouveau.profil
        self.assertTrue(p.en_verification_provisoire)
        self.assertTrue(p.peut_publier)
        self.assertTrue(p.peut_ecrire)
        self.assertFalse(p.peut_demarrer)
        self.assertFalse(p.peut_noter)

    def test_ne_peut_pas_demarrer_une_conversation(self):
        ok = self.client.login(username="nouveau@example.com", password=MOT_DE_PASSE)
        self.assertTrue(ok)
        reponse = self.client.post(reverse("messagerie:demarrer", args=[self.annonce.pk]), {"texte": "Bonjour"})
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(Conversation.objects.count(), 1)  # seulement celle du setUp

    def test_peut_repondre_dans_une_conversation(self):
        ok = self.client.login(username="nouveau@example.com", password=MOT_DE_PASSE)
        self.assertTrue(ok)
        reponse = self.client.post(reverse("messagerie:conversation", args=[self.conversation.pk]), {"texte": "Toujours disponible ?"})
        self.assertEqual(Message.objects.count(), 1)

    def test_peut_publier_pendant_24h(self):
        annonce = creer_annonce(self.nouveau, titre="Stéthoscope", statut=Annonce.BROUILLON)
        from annonces.models import PhotoAnnonce

        PhotoAnnonce.objects.create(annonce=annonce, image=image_test())
        ok = self.client.login(username="nouveau@example.com", password=MOT_DE_PASSE)
        self.assertTrue(ok)
        self.client.post(reverse("annonces:publier", args=[annonce.pk]))
        annonce.refresh_from_db()
        self.assertEqual(annonce.statut, Annonce.PUBLIEE)
        self.assertIn(annonce, Annonce.objects.publiees())


class Regle3TelephoneConfirmeTests(TestCase):
    def setUp(self):
        # Téléphone confirmé, carte jamais envoyée : accès normal sans carte.
        self.membre = creer_membre(email="confirme@example.com", verifie=False)
        p = self.membre.profil
        p.telephone_verifie = True
        p.statut_verification = Profil.INCOMPLET
        p.save()
        self.vendeur = creer_membre(email="vendeur2@example.com")
        self.annonce = creer_annonce(self.vendeur)

    def test_acces_complet_sans_carte(self):
        p = self.membre.profil
        self.assertTrue(p.peut_demarrer)
        self.assertTrue(p.peut_noter)
        self.assertTrue(p.peut_publier)
        ok = self.client.login(username="confirme@example.com", password=MOT_DE_PASSE)
        self.assertTrue(ok)
        reponse = self.client.post(reverse("messagerie:demarrer", args=[self.annonce.pk]), {"texte": "Bonjour"})
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(Conversation.objects.count(), 1)


class Regle4CapSansCarteTests(TestCase):
    def setUp(self):
        self.membre = creer_membre(email="cap@example.com", verifie=False)
        self.profil = self.membre.profil

    def test_deux_publications_maximum_sans_carte(self):
        self.profil.noter_publication()
        self.assertTrue(self.profil.peut_publier)
        self.profil.noter_publication()
        self.assertEqual(self.profil.publications_sans_carte, 2)
        self.assertFalse(self.profil.peut_publier)

    def test_carte_envoyee_debloque(self):
        self.profil.noter_publication()
        self.profil.noter_publication()
        self.profil.statut_verification = Profil.EN_ATTENTE
        self.profil.save()
        self.assertTrue(self.profil.peut_publier)

    def test_total_cumule_supprimer_ou_vendre_ne_redonne_rien(self):
        annonce = creer_annonce(self.membre, titre="Calculatrice")
        self.profil.noter_publication()
        self.profil.noter_publication()
        annonce.delete()  # supprimer ne redonne pas de place
        self.profil.refresh_from_db(fields=["publications_sans_carte"])
        self.assertEqual(self.profil.publications_sans_carte, 2)
        self.assertFalse(self.profil.peut_publier)
        manuel = creer_annonce(self.membre, titre="Manuel")
        Annonce.objects.filter(pk=manuel.pk).update(statut=Annonce.VENDUE)  # vendre non plus
        self.profil.refresh_from_db(fields=["publications_sans_carte"])
        self.assertEqual(self.profil.publications_sans_carte, 2)

    def test_carte_refusee_masque_les_annonces(self):
        self.profil.telephone_verifie = True
        self.profil.statut_verification = Profil.REFUSE
        self.profil.save()
        annonce = creer_annonce(self.membre)
        self.assertTrue(self.profil.annonces_masquees)
        self.assertFalse(self.profil.peut_publier)
        self.assertNotIn(annonce, Annonce.objects.publiees())
        # Renvoi de la carte : tout réapparaît
        self.profil.statut_verification = Profil.EN_ATTENTE
        self.profil.save()
        self.assertIn(annonce, Annonce.objects.publiees())


class Regle5RefusCodeTests(TestCase):
    def setUp(self):
        self.staff = creer_membre(email="equipe@example.com", staff=True)
        self.nouveau = creer_membre(email="refuse@example.com", verifie=False)
        self.annonce = creer_annonce(self.nouveau, titre="Casque")

    def test_refus_masque_puis_confirmation_reapparait(self):
        self.assertIn(self.annonce, Annonce.objects.publiees())
        ok = self.client.login(username="equipe@example.com", password=MOT_DE_PASSE)
        self.assertTrue(ok)
        code = CodeVerification.emettre(self.nouveau)
        entree = CodeVerification.objects.get(utilisateur=self.nouveau, utilise=False)
        # Refuser sans motif : refusé
        reponse = self.client.post(reverse("comptes:refuser_code", args=[entree.pk]), {})
        entree.refresh_from_db()
        self.assertFalse(entree.utilise)
        # Refus avec motif
        self.client.post(reverse("comptes:refuser_code", args=[entree.pk]), {"motif": "Numéro erroné"})
        entree.refresh_from_db()
        self.profil = self.nouveau.profil
        self.profil.refresh_from_db(fields=["telephone_refuse", "motif_refus_telephone"])
        self.assertTrue(self.profil.telephone_refuse)
        self.assertEqual(self.profil.motif_refus_telephone, "Numéro erroné")
        self.assertTrue(self.profil.annonces_masquees)
        self.assertNotIn(self.annonce, Annonce.objects.publiees())
        self.assertFalse(self.profil.peut_publier)
        # Le membre corrige son numéro : refus effacé, sans nouveau délai de 24 h
        ok = self.client.login(username="refuse@example.com", password=MOT_DE_PASSE)
        self.assertTrue(ok)
        self.client.post(reverse("comptes:verification"), {
            "etape": "telephone", "telephone": "76 55 44 33",
        })
        self.profil.refresh_from_db(fields=["telephone", "telephone_refuse"])
        self.assertEqual(self.profil.telephone, "+22376554433")
        self.assertFalse(self.profil.telephone_refuse)
        date_inscription = self.profil.date_inscription
        # Nouveau code demandé et saisi : confirmation, tout réapparaît
        CodeVerification.objects.filter(utilisateur=self.nouveau).delete()  # neutralise le délai de renvoi du test
        code = CodeVerification.emettre(self.nouveau)
        self.assertIsNotNone(code)
        self.assertTrue(CodeVerification.verifier(self.nouveau, code))
        self.profil.refresh_from_db()
        self.assertTrue(self.profil.telephone_verifie)
        self.assertEqual(self.profil.date_inscription, date_inscription)  # aucun nouveau délai de 24 h
        self.assertIn(self.annonce, Annonce.objects.publiees())
        self.assertTrue(self.profil.peut_demarrer)

    def test_refus_reserve_au_staff(self):
        ok = self.client.login(username="refuse@example.com", password=MOT_DE_PASSE)
        self.assertTrue(ok)
        CodeVerification.emettre(self.nouveau)
        entree = CodeVerification.objects.get(utilisateur=self.nouveau, utilise=False)
        reponse = self.client.post(reverse("comptes:refuser_code", args=[entree.pk]), {"motif": "X"})
        entree.refresh_from_db()
        self.assertFalse(entree.utilise)
        self.assertFalse(self.nouveau.profil.telephone_refuse)


class Regle6Expiration24hTests(TestCase):
    def setUp(self):
        self.nouveau = creer_membre(email="expire@example.com", verifie=False)
        vieillir_inscription(self.nouveau.profil, 25)
        self.annonce = creer_annonce(self.nouveau, titre="Table")

    def test_annonces_masquees_par_filtre(self):
        self.assertTrue(self.nouveau.profil.verif_provisoire_expiree)
        self.assertTrue(self.nouveau.profil.annonces_masquees)
        self.assertNotIn(self.annonce, Annonce.objects.publiees())
        self.assertFalse(self.nouveau.profil.peut_publier)

    def test_detail_404_pour_le_public(self):
        reponse = self.client.get(self.annonce.get_absolute_url())
        self.assertEqual(reponse.status_code, 404)

    def test_visibile_apres_confirmation(self):
        p = self.nouveau.profil
        p.telephone_verifie = True
        p.save()
        self.assertIn(self.annonce, Annonce.objects.publiees())


class Regle7MentionEtNoindexTests(TestCase):
    def setUp(self):
        self.nouveau = creer_membre(email="provi@example.com", verifie=False)
        self.annonce = creer_annonce(self.nouveau, titre="Tablier")

    def test_detail_noindex_pendant_la_verification(self):
        reponse = self.client.get(self.annonce.get_absolute_url())
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.context["robots"], "noindex,nofollow")

    def test_hors_sitemap(self):
        self.assertNotIn(self.annonce, list(AnnoncesSitemap().items()))
        self.nouveau.profil.telephone_verifie = True
        self.nouveau.profil.save()
        self.assertIn(self.annonce, list(AnnoncesSitemap().items()))

    def test_mention_disponible_au_template(self):
        reponse = self.client.get(self.annonce.get_absolute_url())
        self.assertTrue(reponse.context["annonce"].vendeur_en_verification)


class Regle8ComptesDejaVerifiesTests(TestCase):
    def test_aucun_droit_perdu(self):
        membre = creer_membre(email="ancien@example.com", verifie=True)
        p = membre.profil
        self.assertTrue(p.est_verifie)
        self.assertTrue(p.peut_publier)
        self.assertTrue(p.peut_demarrer)
        self.assertTrue(p.peut_noter)
        self.assertTrue(p.peut_agir)
        annonce = creer_annonce(membre)
        self.assertIn(annonce, Annonce.objects.publiees())
        self.assertFalse(p.annonces_masquees)


class Regle8SuspensionPrioritaireTests(TestCase):
    def setUp(self):
        self.membre = creer_membre(email="suspendu@example.com", verifie=True)
        p = self.membre.profil
        p.suspendu = True
        p.save()
        self.annonce = creer_annonce(self.membre)

    def test_suspension_avant_tout(self):
        p = self.membre.profil
        self.assertFalse(p.peut_publier)
        self.assertFalse(p.peut_demarrer)
        self.assertFalse(p.peut_ecrire)
        self.assertFalse(p.peut_noter)
        self.assertTrue(p.annonces_masquees)
        self.assertNotIn(self.annonce, Annonce.objects.publiees())
        ok = self.client.login(username="suspendu@example.com", password=MOT_DE_PASSE)
        self.assertTrue(ok)
        reponse = self.client.post(reverse("messagerie:demarrer", args=[creer_annonce(self.membre).pk]), {"texte": "Bonjour"})
        self.assertEqual(reponse.status_code, 302)
