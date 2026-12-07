import os
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import CodeVerification, DemandeVerification, Filiere, Profil, Ville
from .phone import normaliser_telephone
from .testutils import creer_membre, donnees_inscription, image_test

User = get_user_model()
PRIVE = tempfile.mkdtemp(prefix="ocabif-prive-")


class TelephoneTests(TestCase):
    def test_normalisation(self):
        self.assertEqual(normaliser_telephone("70 12 34 56"), "+22370123456")
        self.assertEqual(normaliser_telephone("+223 70-12-34-56"), "+22370123456")
        self.assertEqual(normaliser_telephone("0022370123456"), "+22370123456")
        with self.assertRaises(Exception):
            normaliser_telephone("abc")


class InscriptionTests(TestCase):
    def setUp(self):
        self.donnees = donnees_inscription(email="Fatou@Example.com")

    def test_inscription_cree_profil_non_verifie(self):
        r = self.client.post(reverse("comptes:inscription"), self.donnees)
        self.assertRedirects(r, reverse("comptes:verification"))
        u = User.objects.get(email="fatou@example.com")
        self.assertEqual(u.profil.telephone, "+22376112233")
        self.assertFalse(u.profil.peut_agir)
        self.assertEqual(u.profil.nom_public, "Fatoumata K.")  # l'identité complète n'est pas exposée
        # Parcours principal : une demande de confirmation par message est créée dès l'inscription.
        self.assertTrue(DemandeVerification.objects.filter(utilisateur=u, statut=DemandeVerification.EN_ATTENTE).exists())

    def test_telephone_et_email_uniques(self):
        self.client.post(reverse("comptes:inscription"), self.donnees)
        self.client.logout()
        r = self.client.post(reverse("comptes:inscription"), {**self.donnees, "email": "autre@example.com"})
        self.assertContains(r, "déjà utilisé")
        r = self.client.post(reverse("comptes:inscription"), {**self.donnees, "telephone": "77 00 00 01"})
        self.assertContains(r, "existe déjà")

    def test_connexion_par_email_insensible_a_la_casse(self):
        u = creer_membre("Test@Example.com".lower())
        r = self.client.post(reverse("comptes:connexion"), {"username": "TEST@example.com", "password": "motdepasse-solide-42"})
        self.assertEqual(r.status_code, 302)


class CodeTelephoneTests(TestCase):
    def setUp(self):
        self.u = creer_membre(verifie=False)
        self.client.force_login(self.u)

    def test_code_correct_valide_le_telephone(self):
        code = CodeVerification.emettre(self.u)
        self.assertEqual(len(code), 6)
        self.assertFalse(CodeVerification.verifier(self.u, "000000" if code != "000000" else "111111"))
        self.assertTrue(CodeVerification.verifier(self.u, code))
        self.assertFalse(CodeVerification.verifier(self.u, code), "un code ne sert qu'une fois")

    def test_le_code_n_est_pas_stocke_en_clair(self):
        code = CodeVerification.emettre(self.u)
        self.assertNotIn(code, CodeVerification.objects.get().code_hash)

    def test_code_chiffre_est_visible_uniquement_a_l_equipe(self):
        from unittest import mock
        with mock.patch("comptes.models.secrets.randbelow", return_value=123456):
            CodeVerification.emettre(self.u)
        entree = CodeVerification.objects.get(utilisateur=self.u)
        self.assertNotIn("123456", entree.code_chiffre)
        self.assertEqual(entree.lire_code_pour_equipe(), "123456")
        self.assertNotContains(self.client.get(reverse("comptes:verification")), "123456")

    def test_tableau_equipe_affiche_code_et_lien_whatsapp(self):
        from unittest import mock
        staff = creer_membre("staff-telephone@example.com", staff=True)
        with mock.patch("comptes.models.secrets.randbelow", return_value=654321):
            CodeVerification.emettre(self.u)
        self.client.force_login(staff)
        response = self.client.get(reverse("comptes:gestion_telephones"))
        self.assertContains(response, "654321")
        numero = self.u.profil.telephone.lstrip("+")
        self.assertContains(response, f"wa.me/{numero}")

    def test_code_chiffre_efface_apres_validation(self):
        code = CodeVerification.emettre(self.u)
        entree = CodeVerification.objects.get(utilisateur=self.u)
        self.assertTrue(entree.code_chiffre)
        self.assertTrue(CodeVerification.verifier(self.u, code))
        entree.refresh_from_db()
        self.assertEqual(entree.code_chiffre, "")

    def test_renvoi_limite(self):
        self.assertIsNotNone(CodeVerification.emettre(self.u))
        self.assertIsNone(CodeVerification.emettre(self.u), "pas de 2e envoi dans la minute")

    def test_trop_de_tentatives_invalide_le_code(self):
        code = CodeVerification.emettre(self.u)
        for _ in range(5):
            CodeVerification.verifier(self.u, "999999" if code != "999999" else "888888")
        CodeVerification.verifier(self.u, "999999")
        self.assertFalse(CodeVerification.verifier(self.u, code))

    def test_code_expire(self):
        code = CodeVerification.emettre(self.u)
        CodeVerification.objects.update(expire_le=timezone.now() - timedelta(minutes=1))
        self.assertFalse(CodeVerification.verifier(self.u, code))

    def test_flux_complet_via_la_vue(self):
        # Parcours de secours : l'équipe émet un code, le membre le saisit sur sa page de vérification.
        from unittest import mock
        with mock.patch("comptes.models.secrets.randbelow", return_value=123456):
            CodeVerification.emettre(self.u)
        self.client.post(reverse("comptes:verification"), {"etape": "verifier_code", "code": "123456"})
        self.u.profil.refresh_from_db()
        self.assertTrue(self.u.profil.telephone_verifie)


@override_settings(PRIVATE_ROOT=PRIVE)
class CarteEtudiantTests(TestCase):
    def setUp(self):
        self.u = creer_membre(verifie=False)
        self.u.profil.telephone_verifie = True
        self.u.profil.save()
        self.staff = creer_membre(staff=True)
        self.client.force_login(self.u)

    def _envoyer_carte(self):
        return self.client.post(reverse("comptes:verification"), {"etape": "carte", "carte": image_test("carte.png", (2400, 1500))})

    def test_envoi_passe_en_attente_et_recompresse(self):
        self._envoyer_carte()
        p = Profil.objects.get(pk=self.u.profil.pk)
        self.assertEqual(p.statut_verification, Profil.EN_ATTENTE)
        self.assertTrue(p.carte.name.endswith(".jpg"))
        self.assertTrue(os.path.exists(os.path.join(PRIVE, p.carte.name)))
        # Téléphone confirmé : l'accès complet ne dépend plus de la carte.
        self.assertTrue(p.peut_agir)

    def test_fichier_non_image_refuse(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.post(reverse("comptes:verification"), {"etape": "carte", "carte": SimpleUploadedFile("x.png", b"pas une image", content_type="image/png")})
        self.assertEqual(Profil.objects.get(pk=self.u.profil.pk).statut_verification, Profil.INCOMPLET)

    def test_validation_supprime_la_photo(self):
        self._envoyer_carte()
        p = Profil.objects.get(pk=self.u.profil.pk)
        chemin = os.path.join(PRIVE, p.carte.name)
        self.client.force_login(self.staff)
        r = self.client.post(reverse("comptes:valider", args=[p.pk]))
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertTrue(p.peut_agir)
        self.assertFalse(p.carte)
        self.assertFalse(os.path.exists(chemin), "la photo doit être supprimée après validation")
        self.assertEqual(len(mail.outbox), 1)

    def test_refus_avec_motif_permet_de_renvoyer(self):
        self._envoyer_carte()
        p = Profil.objects.get(pk=self.u.profil.pk)
        self.client.force_login(self.staff)
        self.client.post(reverse("comptes:refuser", args=[p.pk]), {"motif": "Photo floue"})
        p.refresh_from_db()
        self.assertEqual((p.statut_verification, p.motif_refus), (Profil.REFUSE, "Photo floue"))
        self.client.force_login(self.u)
        self._envoyer_carte()
        p.refresh_from_db()
        self.assertEqual(p.statut_verification, Profil.EN_ATTENTE)

    def test_carte_reservee_a_l_equipe(self):
        self._envoyer_carte()
        p = Profil.objects.get(pk=self.u.profil.pk)
        url = reverse("comptes:carte_image", args=[p.pk])
        self.assertEqual(self.client.get(url).status_code, 302)  # un membre est redirigé vers la connexion
        self.client.force_login(self.staff)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(self.client.post(reverse("comptes:valider", args=[p.pk])).status_code, 302)

    def test_membre_ne_peut_pas_valider(self):
        self._envoyer_carte()
        p = Profil.objects.get(pk=self.u.profil.pk)
        r = self.client.post(reverse("comptes:valider", args=[p.pk]))
        p.refresh_from_db()
        self.assertNotEqual(p.statut_verification, Profil.VERIFIE)
        self.assertEqual(r.status_code, 302)


class SuspensionTests(TestCase):
    def test_suspension_met_les_annonces_en_pause_et_se_leve(self):
        from annonces.models import Annonce
        from annonces.models import Categorie  # noqa: F401
        from .moderation import lever_suspension, suspendre_compte
        from .testutils import creer_annonce

        vendeur = creer_membre()
        annonce = creer_annonce(vendeur)
        suspendre_compte(vendeur, "arnaque")
        annonce.refresh_from_db()
        self.assertEqual(annonce.statut, Annonce.SUSPENDUE)
        self.assertFalse(vendeur.profil.peut_agir)
        lever_suspension(vendeur)
        annonce.refresh_from_db()
        vendeur.profil.refresh_from_db()
        self.assertEqual(annonce.statut, Annonce.PUBLIEE)
        self.assertTrue(vendeur.profil.peut_agir)

    def test_membre_suspendu_ne_peut_pas_contacter(self):
        from .moderation import suspendre_compte
        from .testutils import creer_annonce

        vendeur, acheteur = creer_membre(), creer_membre()
        annonce = creer_annonce(vendeur)
        suspendre_compte(acheteur, "test")
        self.client.force_login(acheteur)
        r = self.client.post(reverse("messagerie:demarrer", args=[annonce.pk]), {"texte": "Bonjour"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(annonce.conversations.count(), 0)


class AccesEquipeTests(TestCase):
    """Boutons Gestion et Administration visibles uniquement du staff."""

    def test_staff_voit_gestion_et_administration(self):
        from .testutils import creer_membre

        staff = creer_membre(email="equipe-lien@example.com", staff=True)
        self.client.force_login(staff)
        r = self.client.get(reverse("comptes:mon_compte"))
        self.assertEqual(r.status_code, 200)
        texte = r.content.decode()
        self.assertIn('href="/gestion/"', texte)
        self.assertIn('href="/admin/"', texte)
        self.assertIn(">Gestion</span></a>", texte)  # onglet mobile

    def test_membre_ne_voit_rien(self):
        from .testutils import creer_membre

        membre = creer_membre(email="membre-lien@example.com")
        self.client.force_login(membre)
        r = self.client.get(reverse("comptes:mon_compte"))
        self.assertEqual(r.status_code, 200)
        texte = r.content.decode()
        self.assertNotIn('href="/gestion/"', texte)
        self.assertNotIn('href="/admin/"', texte)


class InscriptionMondeTests(TestCase):
    """Pays, ville et filière à l'inscription ; « Autre » enrichit la liste pour tous."""

    def test_inscription_avec_pays_ville_et_filiere_de_la_liste(self):
        from .testutils import donnees_inscription

        r = self.client.post(reverse("comptes:inscription"), donnees_inscription())
        self.assertRedirects(r, reverse("comptes:verification"))
        profil = Profil.objects.get(utilisateur__email="fatou@example.com")
        self.assertEqual(profil.pays.code, "ML")
        self.assertEqual(profil.ville.nom, "Bamako")
        self.assertTrue(profil.filiere)
        self.assertEqual(profil.lieu_affiche, "Bamako, Mali")
        self.assertTrue(profil.filiere_affichee)

    def test_ville_autre_attend_la_validation_avant_detre_partagee(self):
        from .testutils import donnees_inscription

        r = self.client.post(reverse("comptes:inscription"), donnees_inscription(
            ville="autre", ville_autre=" bobo-dioulasso ", quartier="",
        ))
        self.assertRedirects(r, reverse("comptes:verification"))
        ville = Ville.objects.get(nom="Bobo-dioulasso")
        self.assertEqual(ville.pays.code, "ML")
        self.assertFalse(ville.validee)  # invisible des autres membres jusqu'à validation

        self.client.logout()
        self.assertNotContains(self.client.get(reverse("comptes:inscription")), "Bobo-dioulasso")

        Ville.objects.filter(pk=ville.pk).update(validee=True)  # validation par l'équipe
        second = donnees_inscription(email="moussa@example.com", telephone="76 44 55 66", quartier="")
        second["ville"] = str(ville.pk)
        r2 = self.client.post(reverse("comptes:inscription"), second)
        self.assertRedirects(r2, reverse("comptes:verification"))
        self.assertEqual(Profil.objects.get(utilisateur__email="moussa@example.com").ville, ville)

    def test_ville_autre_sans_pays_ou_vide_refusee(self):
        from .testutils import donnees_inscription

        r = self.client.post(reverse("comptes:inscription"), donnees_inscription(ville="autre", ville_autre=""))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Indiquez le nom de votre ville")
        r = self.client.post(reverse("comptes:inscription"), donnees_inscription(pays="", ville="autre", ville_autre="Test"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Choisissez votre pays.")

    def test_filiere_autre_attend_la_validation_avant_detre_partagee(self):
        from .testutils import donnees_inscription

        r = self.client.post(reverse("comptes:inscription"), donnees_inscription(
            filiere="autre", filiere_autre="  astronomie ",
        ))
        self.assertRedirects(r, reverse("comptes:verification"))
        filiere = Filiere.objects.get(nom="Astronomie")
        self.assertFalse(filiere.validee)  # invisible des autres membres jusqu'à validation
        self.assertEqual(Profil.objects.get(utilisateur__email="fatou@example.com").filiere, filiere)

        self.client.logout()
        self.assertNotContains(self.client.get(reverse("comptes:inscription")), "Astronomie")

        Filiere.objects.filter(pk=filiere.pk).update(validee=True)  # validation par l'équipe
        self.assertContains(self.client.get(reverse("comptes:inscription")), "Astronomie")

    def test_ville_obligatoire(self):
        from .testutils import donnees_inscription

        r = self.client.post(reverse("comptes:inscription"), donnees_inscription(ville=""))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Choisissez votre ville.")


class DeviseAffichageTests(TestCase):
    """Conversion informative à l'affichage : taux statiques, FCFA référence, aucun service externe."""

    def setUp(self):
        from .testutils import creer_annonce, creer_membre

        self.membre = creer_membre("devise@example.com")
        self.annonce = creer_annonce(self.membre)

    def test_defaut_fcfa_pour_anonyme(self):
        r = self.client.get("/annonces/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "prix-conv")
        self.assertContains(r, "FCFA")

    def test_devise_du_pays_du_profil(self):
        from .models import Pays

        self.membre.profil.pays = Pays.objects.get(code="FR")
        self.membre.profil.save(update_fields=["pays"])
        self.client.force_login(self.membre)
        r = self.client.get("/annonces/")
        self.assertContains(r, "prix-conv")
        self.assertContains(r, "≈ 23 €")  # 15 000 XOF

    def test_cookie_de_preference(self):
        self.client.cookies["ocdevise"] = "USD"
        r = self.client.get("/annonces/")
        self.assertContains(r, "≈ 25 $")  # 15 000 × 0,00167

    def test_cookie_inconnu_retourne_au_fcfa(self):
        self.client.cookies["ocdevise"] = "XXX"
        r = self.client.get("/annonces/")
        self.assertNotContains(r, "prix-conv")

    def test_pays_devise_absente_de_la_table_retourne_au_fcfa(self):
        from .models import Pays

        self.membre.profil.pays = Pays.objects.get(code="FR")
        self.membre.profil.save(update_fields=["pays"])
        Pays.objects.filter(code="FR").update(devise="ZZZ")
        self.client.force_login(self.membre)
        r = self.client.get("/annonces/")
        self.assertNotContains(r, "prix-conv")

    def test_parite_fixe_eur(self):
        from annonces.devises import convertir

        self.assertEqual(convertir(65596, "EUR"), 100)
        self.assertIsNone(convertir(15000, "XOF"))
        self.assertIsNone(convertir(15000, "ZZZ"))
        self.assertEqual(convertir(500, "USD"), 1)  # jamais « ≈ 0 »
