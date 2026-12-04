"""Tests de la vérification provisoire (délai 48 h, parcours par message, sécurité)."""
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from annonces.models import Annonce
from annonces.sitemaps import AnnoncesSitemap
from comptes.models import CanalVerification, CodeVerification, DemandeVerification, Profil
from demandes.models import Demande
from demandes.sitemaps import DemandesSitemap
from messagerie.models import Conversation, Message

from .testutils import creer_annonce, creer_membre, image_test

MOT_DE_PASSE = "motdepasse-solide-42"


def vieillir_inscription(profil, heures):
    """Rejoue une inscription passée (date_inscription est auto_now_add)."""
    Profil.objects.filter(pk=profil.pk).update(date_inscription=timezone.now() - timedelta(hours=heures))
    profil.refresh_from_db(fields=["date_inscription"])


class RegleADelaiProvisoireTests(TestCase):
    def test_reglages_48h_et_72h(self):
        self.assertEqual(settings.VERIF_PROVISOIRE_H, 48)
        self.assertEqual(settings.VERIF_MESSAGE_VALIDITE_H, 72)
        self.assertEqual(settings.CODE_TEL_VALIDITE_MIN, 1440)

    def test_demande_valable_72h(self):
        membre = creer_membre(verifie=False)
        demande = DemandeVerification.emettre(membre)
        restant = demande.expire_le - timezone.now()
        self.assertTrue(timedelta(hours=71, minutes=55) < restant <= timedelta(hours=72))

    def test_provisoire_pendant_48h_puis_masque(self):
        membre = creer_membre(verifie=False)
        self.assertTrue(membre.profil.en_verification_provisoire)
        vieillir_inscription(membre.profil, 47)
        self.assertTrue(membre.profil.en_verification_provisoire)
        vieillir_inscription(membre.profil, 49)
        self.assertTrue(membre.profil.verif_provisoire_expiree)
        self.assertTrue(membre.profil.annonces_masquees)
        annonce = creer_annonce(membre)
        self.assertNotIn(annonce, Annonce.objects.publiees())
        self.assertEqual(self.client.get(annonce.get_absolute_url()).status_code, 404)


class RegleBParcoursMessageTests(TestCase):
    donnees = {
        "first_name": "Fatoumata", "last_name": "Keita", "email": "fatou@example.com", "telephone": "76 11 22 33",
        "faculte": "FAPH", "password1": "un-mot-de-passe-solide-9", "password2": "un-mot-de-passe-solide-9", "accepte": "on",
    }

    def setUp(self):
        CanalVerification.objects.create(type="whatsapp", operateur="orange", numero="70 11 22 33", ordre=1)
        CanalVerification.objects.create(type="sms", operateur="orange", numero="70 11 22 33", ordre=2)

    def test_inscription_cree_une_demande_de_message(self):
        r = self.client.post(reverse("comptes:inscription"), self.donnees)
        self.assertRedirects(r, reverse("comptes:verification"))
        u = Profil.objects.exclude(telephone="").first().utilisateur
        demande = DemandeVerification.objects.get(utilisateur=u, statut=DemandeVerification.EN_ATTENTE)
        self.assertRegex(demande.code, r"^OCA-\d{6}$")
        self.assertFalse(CodeVerification.objects.filter(utilisateur=u).exists())
        # La page de vérification propose le gros bouton WhatsApp avec le message prérempli.
        self.client.force_login(u)
        r = self.client.get(reverse("comptes:verification"))
        self.assertContains(r, "Confirmer sur WhatsApp")
        self.assertContains(r, "wa.me/22370112233?text=")
        self.assertContains(r, "Envoyer par SMS")
        self.assertNotContains(r, "ancien parcours")
        # Le champ code n'apparaît pas sans code de secours.
        self.assertNotContains(r, "verifier_code")

    def test_sans_canal_message_clair(self):
        CanalVerification.objects.all().delete()
        self.client.post(reverse("comptes:inscription"), self.donnees)
        u = Profil.objects.exclude(telephone="").first().utilisateur
        self.client.force_login(u)
        self.assertContains(self.client.get(reverse("comptes:verification")), "Aucun numéro de confirmation")

    def test_demande_expiree_regeneree(self):
        self.client.post(reverse("comptes:inscription"), self.donnees)
        u = Profil.objects.exclude(telephone="").first().utilisateur
        self.client.force_login(u)
        DemandeVerification.objects.update(expire_le=timezone.now() - timedelta(hours=1))
        self.client.post(reverse("comptes:verification"), {"etape": "demander_message"})
        self.assertEqual(DemandeVerification.objects.filter(
            utilisateur=u, statut=DemandeVerification.EN_ATTENTE, expire_le__gt=timezone.now()).count(), 1)

    def test_gestion_liste_recherche_confirme_refuse(self):
        self.client.post(reverse("comptes:inscription"), self.donnees)
        u = Profil.objects.exclude(telephone="").first().utilisateur
        demande = DemandeVerification.objects.get(utilisateur=u)
        staff = creer_membre("equipe@example.com", staff=True)
        self.client.force_login(staff)
        r = self.client.get(reverse("comptes:gestion_telephones"))
        self.assertContains(r, demande.code)
        self.assertContains(r, u.profil.telephone)
        self.assertContains(r, "Confirmer")
        # Recherche par code
        r = self.client.get(reverse("comptes:gestion_telephones") + f"?q={demande.code}")
        self.assertContains(r, demande.code)
        r = self.client.get(reverse("comptes:gestion_telephones") + "?q=OCA-999999")
        self.assertNotContains(r, demande.code)
        # Refus sans motif : refusé ; avec motif : telephone_refuse + masquage
        self.client.post(reverse("comptes:refuser_telephone", args=[demande.pk]), {})
        demande.refresh_from_db()
        self.assertEqual(demande.statut, DemandeVerification.EN_ATTENTE)
        self.client.post(reverse("comptes:refuser_telephone", args=[demande.pk]), {"motif": "Message introuvable"})
        u.profil.refresh_from_db()
        self.assertTrue(u.profil.telephone_refuse)
        self.assertEqual(u.profil.motif_refus_telephone, "Message introuvable")
        self.assertTrue(u.profil.annonces_masquees)
        self.assertEqual(len(mail.outbox), 1)
        # Aucun nouveau délai provisoire : le refus ne saute pas tout seul
        self.assertFalse(u.profil.en_verification_provisoire)

    def test_confirmation_via_les_vues(self):
        self.client.post(reverse("comptes:inscription"), self.donnees)
        u = Profil.objects.exclude(telephone="").first().utilisateur
        demande = DemandeVerification.objects.get(utilisateur=u)
        staff = creer_membre("equipe2@example.com", staff=True)
        self.client.force_login(staff)
        self.client.post(reverse("comptes:confirmer_telephone", args=[demande.pk]))
        u.profil.refresh_from_db()
        self.assertTrue(u.profil.telephone_verifie)
        self.assertFalse(u.profil.telephone_refuse)

    def test_code_secours_par_le_staff_puis_saisie_par_le_membre(self):
        self.client.post(reverse("comptes:inscription"), self.donnees)
        u = Profil.objects.exclude(telephone="").first().utilisateur
        Profil.objects.filter(pk=u.profil.pk).update(telephone_refuse=True, motif_refus_telephone="Faux numéro")
        demande = DemandeVerification.objects.get(utilisateur=u)
        staff = creer_membre("equipe3@example.com", staff=True)
        self.client.force_login(staff)
        self.client.post(reverse("comptes:envoyer_code_secours", args=[demande.pk]))
        code = CodeVerification.objects.get(utilisateur=u, utilise=False).lire_code_pour_equipe()
        self.assertTrue(code)
        # Le membre voit maintenant le champ de saisie du code et le confirme.
        self.client.force_login(u)
        r = self.client.get(reverse("comptes:verification"))
        self.assertContains(r, "verifier_code")
        self.client.post(reverse("comptes:verification"), {"etape": "verifier_code", "code": code})
        u.profil.refresh_from_db()
        self.assertTrue(u.profil.telephone_verifie)
        self.assertFalse(u.profil.telephone_refuse, "la confirmation lève le refus")
        self.assertEqual(u.profil.motif_refus_telephone, "")


class RegleC1ChangementNumeroTests(TestCase):
    def setUp(self):
        self.u = creer_membre(email="numero@example.com", verifie=False)
        self.client.force_login(self.u)

    def test_numero_invalide_affiche_les_erreurs(self):
        numero_avant = self.u.profil.telephone
        r = self.client.post(reverse("comptes:verification"), {"etape": "telephone", "telephone": "abc"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("telephone", r.context["telephone_form"].errors)
        self.assertIn("Numéro invalide", str(r.context["telephone_form"].errors))
        self.u.profil.refresh_from_db(fields=["telephone"])
        self.assertEqual(self.u.profil.telephone, numero_avant)

    def test_changement_invalide_codes_et_demandes_et_garde_le_refus(self):
        p = self.u.profil
        p.telephone_refuse = True
        p.motif_refus_telephone = "Faux numéro"
        p.save()
        code = CodeVerification.emettre(self.u)
        demande = DemandeVerification.emettre(self.u)
        r = self.client.post(reverse("comptes:verification"), {"etape": "telephone", "telephone": "76 99 88 77"})
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.telephone, "+22376998877")
        self.assertTrue(p.telephone_refuse, "le refus n'est levé que par une confirmation")
        self.assertTrue(CodeVerification.objects.get(utilisateur=self.u).utilise)
        demande.refresh_from_db()
        self.assertEqual(demande.statut, DemandeVerification.REFUSEE)
        # Une nouvelle demande est possible malgré l'ancienne (conservée pour l'anti-abus).
        self.assertIsNotNone(DemandeVerification.emettre(self.u))

    def test_meme_numero_ne_touche_a_rien(self):
        CodeVerification.emettre(self.u)
        demande = DemandeVerification.emettre(self.u)
        self.client.post(reverse("comptes:verification"), {"etape": "telephone", "telephone": self.u.profil.telephone})
        demande.refresh_from_db()
        self.assertEqual(demande.statut, DemandeVerification.EN_ATTENTE)
        self.assertFalse(CodeVerification.objects.get(utilisateur=self.u).utilise)


class RegleC2RecherchesMasqueesTests(TestCase):
    @staticmethod
    def creer_demande(auteur, titre):
        from annonces.models import Categorie

        cat = Categorie.objects.first() or Categorie.objects.create(nom="Livres", slug="livres")
        return Demande.objects.create(auteur=auteur, categorie=cat, titre=titre, description="Recherche d'occasion.")

    def setUp(self):
        self.auteur = creer_membre(email="chercheur@example.com", verifie=False)
        self.demande = self.creer_demande(self.auteur, "Atlas cherché")

    def test_masquees_apres_expiration(self):
        vieillir_inscription(self.auteur.profil, 49)
        self.assertNotIn(self.demande, Demande.objects.visibles())
        self.assertEqual(self.client.get(self.demande.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(reverse("demandes:liste")), "Atlas cherché")
        self.assertNotIn(self.demande, list(DemandesSitemap().items()))
        # l'auteur voit toujours sa recherche
        self.client.force_login(self.auteur)
        self.assertEqual(self.client.get(self.demande.get_absolute_url()).status_code, 200)

    def test_noindex_et_hors_sitemap_pendant_la_verification(self):
        self.assertNotIn(self.demande, list(DemandesSitemap().items()))
        r = self.client.get(self.demande.get_absolute_url())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["robots"], "noindex,follow")

    def test_visibles_apres_confirmation(self):
        p = self.auteur.profil
        p.telephone_verifie = True
        p.save()
        self.assertIn(self.demande, Demande.objects.visibles())
        self.assertIn(self.demande, list(DemandesSitemap().items()))


class RegleC3ModificationAnnonceEnLigneTests(TestCase):
    def test_modifier_ne_compte_pas_une_publication(self):
        from annonces.models import PhotoAnnonce
        u = creer_membre(email="modo@example.com", verifie=False)
        annonce = creer_annonce(u, titre="Sac à dos", statut=Annonce.BROUILLON)
        PhotoAnnonce.objects.create(annonce=annonce, image=image_test())
        self.client.force_login(u)
        self.client.post(reverse("annonces:publier", args=[annonce.pk]))
        annonce.refresh_from_db()
        self.assertEqual(annonce.statut, Annonce.PUBLIEE)
        u.profil.refresh_from_db(fields=["publications_sans_carte"])
        self.assertEqual(u.profil.publications_sans_carte, 1)
        cat = annonce.categorie
        # Modification + republication : pas de comptage supplémentaire, pas de blocage, pas de brouillon.
        r = self.client.post(reverse("annonces:modifier", args=[annonce.pk]), {
            "titre": "Sac à dos renforcé", "categorie": cat.pk, "description": "Description détaillée de l'objet.", "prix": 9000,
            "etat": "bon", "ville": "Bamako", "action": "publier",
        })
        annonce.refresh_from_db()
        self.assertEqual(annonce.statut, Annonce.PUBLIEE)
        self.assertEqual(annonce.titre, "Sac à dos renforcé")
        u.profil.refresh_from_db(fields=["publications_sans_carte"])
        self.assertEqual(u.profil.publications_sans_carte, 1)
        # Le quota bloquant ne s'applique pas à la modification d'une annonce déjà en ligne.
        Profil.objects.filter(pk=u.profil.pk).update(publications_sans_carte=settings.PUB_SANS_CARTE_MAX)
        u.profil.refresh_from_db()
        r = self.client.post(reverse("annonces:modifier", args=[annonce.pk]), {
            "titre": "Sac à dos ultime", "categorie": cat.pk, "description": "Description détaillée de l'objet.", "prix": 9000,
            "etat": "bon", "ville": "Bamako", "action": "publier",
        })
        annonce.refresh_from_db()
        self.assertEqual(annonce.statut, Annonce.PUBLIEE)
        self.assertEqual(annonce.titre, "Sac à dos ultime")


class RegleC4C5SecuriteTests(TestCase):
    def test_gestion_affiche_les_ventes(self):
        staff = creer_membre("equipe4@example.com", staff=True)
        self.client.force_login(staff)
        r = self.client.get(reverse("comptes:gestion"))
        self.assertContains(r, "ventes confirmées")

    def test_apercu_masque_en_404(self):
        u = creer_membre(email="cache@example.com", verifie=False)
        annonce = creer_annonce(u)
        vieillir_inscription(u.profil, 49)
        self.assertEqual(self.client.get(reverse("annonces:apercu", args=[annonce.pk])).status_code, 404)

    def test_pas_de_proposition_avec_une_annonce_masquee(self):
        vendeur = creer_membre(email="vendeur-pro@example.com", verifie=False)
        annonce = creer_annonce(vendeur, "Objet masqué")
        from annonces.models import Categorie

        cat = Categorie.objects.first() or Categorie.objects.create(nom="Livres", slug="livres")
        demande = Demande.objects.create(
            auteur=creer_membre(email="demandeur@example.com"), categorie=cat,
            titre="Objet recherché", description="Recherche d'occasion.",
        )
        vieillir_inscription(vendeur.profil, 49)
        self.client.force_login(vendeur)
        r = self.client.post(reverse("demandes:proposer", args=[demande.pk]), {"annonce": annonce.pk})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(demande.propositions.count(), 0)


class Regles8VerifiesEtSuspensionTests(TestCase):
    def test_comptes_deja_verifies_ne_perdent_rien(self):
        membre = creer_membre(email="ancien@example.com", verifie=True)
        p = membre.profil
        self.assertTrue(p.est_verifie)  # badge « Étudiant vérifié » réservé aux cartes validées
        self.assertTrue(p.peut_publier and p.peut_demarrer and p.peut_noter)
        annonce = creer_annonce(membre)
        self.assertIn(annonce, Annonce.objects.publiees())
        self.assertIn(annonce, list(AnnoncesSitemap().items()))

    def test_suspension_prioritaire(self):
        membre = creer_membre(email="suspendu@example.com", verifie=True)
        p = membre.profil
        p.suspendu = True
        p.save()
        annonce = creer_annonce(membre)
        self.assertFalse(p.peut_publier and p.peut_demarrer and p.peut_noter)
        self.assertTrue(p.annonces_masquees)
        self.assertNotIn(annonce, Annonce.objects.publiees())
        self.assertNotIn(annonce, list(AnnoncesSitemap().items()))



class Point1ClotureApresConfirmationTests(TestCase):
    """Toute confirmation clôture demandes et codes en attente ; refus sans effet sur un profil confirmé."""

    donnees = {
        "first_name": "Fatoumata", "last_name": "Keita", "email": "fatou@example.com", "telephone": "76 11 22 33",
        "faculte": "FAPH", "password1": "un-mot-de-passe-solide-9", "password2": "un-mot-de-passe-solide-9", "accepte": "on",
    }

    def setUp(self):
        CanalVerification.objects.create(type="whatsapp", operateur="orange", numero="70 11 22 33", ordre=1)
        self.client.post(reverse("comptes:inscription"), self.donnees)
        self.u = Profil.objects.exclude(telephone="").first().utilisateur
        self.staff = creer_membre("equipe-cloture@example.com", staff=True)

    def demande(self):
        return DemandeVerification.objects.get(utilisateur=self.u, statut=DemandeVerification.EN_ATTENTE)

    def test_confirmation_par_code_secours_clore_les_demandes_et_codes(self):
        demande = self.demande()
        self.client.force_login(self.staff)
        self.client.post(reverse("comptes:envoyer_code_secours", args=[demande.pk]))
        code = CodeVerification.objects.get(utilisateur=self.u, utilise=False).lire_code_pour_equipe()
        self.client.force_login(self.u)
        self.client.post(reverse("comptes:verification"), {"etape": "verifier_code", "code": code})
        self.u.profil.refresh_from_db()
        self.assertTrue(self.u.profil.telephone_verifie)
        demande.refresh_from_db()
        self.assertNotEqual(demande.statut, DemandeVerification.EN_ATTENTE)
        self.assertFalse(CodeVerification.objects.filter(utilisateur=self.u, utilise=False).exists())
        # La gestion ne liste plus aucune demande pour ce membre confirmé.
        self.client.force_login(self.staff)
        r = self.client.get(reverse("comptes:gestion_telephones"))
        self.assertNotContains(r, demande.code)
        self.assertEqual(r.context["demandes"], [])

    def test_confirmation_par_equipe_clore_les_autres_demandes_et_codes(self):
        demande = self.demande()
        CodeVerification.emettre(self.u)
        residue = DemandeVerification.objects.create(
            utilisateur=self.u, code="OCA-000009", telephone=self.u.profil.telephone,
            expire_le=timezone.now() + timedelta(hours=2),
        )
        self.client.force_login(self.staff)
        self.client.post(reverse("comptes:confirmer_telephone", args=[demande.pk]))
        self.u.profil.refresh_from_db()
        self.assertTrue(self.u.profil.telephone_verifie)
        residue.refresh_from_db()
        self.assertEqual(residue.statut, DemandeVerification.REFUSEE)
        self.assertTrue(CodeVerification.objects.filter(utilisateur=self.u).exclude(code_chiffre="").exists() is False)

    def test_refus_demande_sur_membre_confirme_ne_touche_pas_au_profil(self):
        demande = self.demande()
        self.client.force_login(self.staff)
        self.client.post(reverse("comptes:confirmer_telephone", args=[demande.pk]))
        residue = DemandeVerification.objects.create(
            utilisateur=self.u, code="OCA-000008", telephone=self.u.profil.telephone,
            expire_le=timezone.now() + timedelta(hours=2),
        )
        r = self.client.post(reverse("comptes:refuser_telephone", args=[residue.pk]), {"motif": "Test"}, follow=True)
        self.assertContains(r, "déjà confirmé")
        self.u.profil.refresh_from_db()
        self.assertTrue(self.u.profil.telephone_verifie)
        self.assertFalse(self.u.profil.telephone_refuse)
        self.assertEqual(self.u.profil.motif_refus_telephone, "")
        residue.refresh_from_db()
        self.assertEqual(residue.statut, DemandeVerification.REFUSEE)

    def test_refus_code_et_secours_sur_membre_confirme_sans_effet_profil(self):
        demande = self.demande()
        self.client.force_login(self.staff)
        self.client.post(reverse("comptes:confirmer_telephone", args=[demande.pk]))
        CodeVerification.emettre(self.u)
        objet = CodeVerification.objects.get(utilisateur=self.u, utilise=False)
        r = self.client.post(reverse("comptes:refuser_code", args=[objet.pk]), {"motif": "Test"}, follow=True)
        self.assertContains(r, "déjà confirmé")
        residue = DemandeVerification.objects.create(
            utilisateur=self.u, code="OCA-000006", telephone=self.u.profil.telephone,
            expire_le=timezone.now() + timedelta(hours=2),
        )
        r = self.client.post(reverse("comptes:envoyer_code_secours", args=[residue.pk]), follow=True)
        self.assertContains(r, "déjà confirmé")
        # Le profil confirmé n'est jamais modifié : ni refus, ni masquage.
        self.u.profil.refresh_from_db()
        self.assertTrue(self.u.profil.telephone_verifie)
        self.assertFalse(self.u.profil.telephone_refuse)
        self.assertEqual(self.u.profil.motif_refus_telephone, "")
        self.u.profil.refresh_from_db()
        self.assertTrue(self.u.profil.telephone_verifie)
        self.assertFalse(self.u.profil.telephone_refuse)
        self.assertEqual(self.u.profil.motif_refus_telephone, "")
        self.assertFalse(CodeVerification.objects.filter(utilisateur=self.u, utilise=False).exists())

    def test_gestion_ne_compte_que_les_demandes_des_non_confirmes(self):
        demande = self.demande()
        self.client.force_login(self.staff)
        r = self.client.get(reverse("comptes:gestion"))
        self.assertEqual(r.context["nb_telephones"], 1)
        self.client.post(reverse("comptes:confirmer_telephone", args=[demande.pk]))
        # Une demande résiduelle en attente pour un membre confirmé n'est ni listée ni comptée.
        DemandeVerification.objects.create(
            utilisateur=self.u, code="OCA-000007", telephone=self.u.profil.telephone,
            expire_le=timezone.now() + timedelta(hours=2),
        )
        r = self.client.get(reverse("comptes:gestion"))
        self.assertEqual(r.context["nb_telephones"], 0)
        r = self.client.get(reverse("comptes:gestion_telephones"))
        self.assertEqual(r.context["demandes"], [])


class Point2PropositionAuteurMasqueTests(TestCase):
    def test_proposer_refuse_une_recherche_d_auteur_masque(self):
        from annonces.models import Categorie

        cat = Categorie.objects.first() or Categorie.objects.create(nom="Livres", slug="livres")
        auteur = creer_membre(email="auteur-masque@example.com", verifie=False)
        demande = Demande.objects.create(auteur=auteur, categorie=cat, titre="Calculatrice Texas", description="Recherche d'occasion.")
        vendeur = creer_membre(email="vendeur-sec@example.com")
        annonce = creer_annonce(vendeur)
        vieillir_inscription(auteur.profil, 49)
        self.client.force_login(vendeur)
        r = self.client.post(reverse("demandes:proposer", args=[demande.pk]), {"annonce": annonce.pk})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(demande.propositions.count(), 0)
        self.assertFalse(Conversation.objects.filter(annonce=annonce, acheteur=auteur).exists())


class Point3PhotosAnnonceEnLigneTests(TestCase):
    def test_modifier_ne_peut_pas_retirer_toutes_les_photos(self):
        from annonces.models import PhotoAnnonce

        u = creer_membre(email="photos@example.com", verifie=False)
        annonce = creer_annonce(u, titre="Casque de moto", statut=Annonce.BROUILLON)
        p1 = PhotoAnnonce.objects.create(annonce=annonce, image=image_test())
        self.client.force_login(u)
        self.client.post(reverse("annonces:publier", args=[annonce.pk]))
        annonce.refresh_from_db()
        self.assertEqual(annonce.statut, Annonce.PUBLIEE)
        cat = annonce.categorie
        r = self.client.post(reverse("annonces:modifier", args=[annonce.pk]), {
            "titre": "Casque de moto intégral", "categorie": cat.pk, "description": "Description détaillée de l'objet.",
            "prix": 9000, "etat": "bon", "ville": "Bamako", "action": "publier", "supprimer_photos": [p1.pk],
        })
        self.assertEqual(r.status_code, 200)
        self.assertIn("__all__", r.context["form"].errors)
        annonce.refresh_from_db()
        self.assertEqual(annonce.statut, Annonce.PUBLIEE)
        self.assertEqual(annonce.photos.count(), 1)
        self.assertTrue(annonce.photos.filter(pk=p1.pk).exists())
