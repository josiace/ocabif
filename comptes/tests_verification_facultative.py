"""Partie 2 : vérification facultative — pièce selon le type de compte, quota d'annonces actives, stockage privé."""
import tempfile

from django.conf import settings
from django.core.files.storage import FileSystemStorage, storages
from django.test import TestCase, override_settings
from django.urls import reverse

from annonces.models import Annonce
from comptes.models import Profil
from comptes.testutils import creer_annonce, creer_membre, image_test

PRIVE = tempfile.mkdtemp(prefix="ocabif-prive-test-")


class QuotaSansPieceTests(TestCase):
    def setUp(self):
        self.u = creer_membre(email="quota@example.com", verifie=False)
        self.u.profil.telephone_verifie = True
        self.u.profil.save()

    def _n_annonces(self, n):
        for i in range(n):
            a = creer_annonce(self.u, titre=f"Objet actif {i}", statut=Annonce.BROUILLON)
            a.publier()

    def test_cinq_annonces_actives_sans_piece_autorisees(self):
        self._n_annonces(settings.ANNONCES_SANS_CARTE_MAX - 1)
        self.assertTrue(self.u.profil.peut_publier)
        self._n_annonces(1)
        self.assertFalse(self.u.profil.peut_publier)  # 5 en ligne : la 6e exige une pièce

    def test_limite_depassee_bloque_la_publication(self):
        self._n_annonces(settings.ANNONCES_SANS_CARTE_MAX + 1)
        self.assertFalse(self.u.profil.peut_publier)
        self.client.force_login(self.u)
        a = creer_annonce(self.u, titre="Une de trop", statut=Annonce.BROUILLON)
        r = self.client.post(reverse("annonces:publier", args=[a.pk]), follow=True)
        a.refresh_from_db()
        self.assertEqual(a.statut, Annonce.BROUILLON)
        self.assertContains(r, "sans pièce vérifiée")

    def test_vendre_une_annonce_libere_une_place(self):
        self._n_annonces(settings.ANNONCES_SANS_CARTE_MAX)
        a = Annonce.objects.filter(vendeur=self.u, statut=Annonce.PUBLIEE).first()
        a.statut = Annonce.VENDUE
        a.save(update_fields=["statut"])
        self.assertTrue(self.u.profil.peut_publier)

    def test_piece_envoyee_leve_la_limite(self):
        self._n_annonces(settings.ANNONCES_SANS_CARTE_MAX + 1)
        p = self.u.profil
        p.carte.save("carte.jpg", image_test(), save=False)
        p.statut_verification = Profil.EN_ATTENTE
        p.save()
        self.assertTrue(p.peut_publier)

    def test_le_reglage_est_modifiable(self):
        with override_settings(ANNONCES_SANS_CARTE_MAX=1):
            self._n_annonces(2)
            self.assertFalse(self.u.profil.peut_publier)


class PieceSelonTypeCompteTests(TestCase):
    def test_badge_etudiant_verifie(self):
        p = creer_membre(email="etu2@example.com").profil
        self.assertEqual(p.badge_verification, "Étudiant vérifié")

    def test_badge_identite_verifiee_pour_particulier(self):
        p = creer_membre(email="part2@example.com").profil
        p.type_compte = Profil.PARTICULIER
        p.save()
        self.assertEqual(p.badge_verification, "Identité vérifiée")

    def test_la_page_verification_propose_la_bonne_piece(self):
        u = creer_membre(email="part3@example.com")
        u.profil.type_compte = Profil.PARTICULIER
        u.profil.save()
        self.client.force_login(u)
        r = self.client.get(reverse("comptes:verification"))
        self.assertContains(r, "pièce d'identité")
        self.assertNotContains(r, "Photo de votre carte d'étudiant")

    def test_le_staff_valide_avec_le_type_du_compte(self):
        u = creer_membre(email="part4@example.com")
        p = u.profil
        p.type_compte = Profil.PARTICULIER
        p.carte.save("carte.jpg", image_test(), save=False)
        p.statut_verification = Profil.EN_ATTENTE
        p.save()
        staff = creer_membre(email="equipe5@example.com", staff=True)
        self.client.force_login(staff)
        self.client.post(reverse("comptes:valider", args=[p.pk]))
        p.refresh_from_db()
        self.assertEqual(p.statut_verification, Profil.VERIFIE)
        self.assertEqual(p.type_verification, "particulier")
        self.assertFalse(bool(p.carte))  # photo supprimée après validation


class StockagePriveTests(TestCase):
    @override_settings(PRIVE=PRIVE)
    def test_la_carte_n_a_jamais_d_url_publique(self):
        from django.core.files.base import ContentFile

        u = creer_membre(email="prive@example.com")
        p = u.profil
        p.carte.save("carte.jpg", ContentFile(b"jpeg-fake"), save=True)
        url = p.carte.url
        self.assertTrue(url.startswith("/interdit/"))
        self.assertFalse(url.startswith(settings.MEDIA_URL))
        self.assertFalse(url.startswith("http"))

    @override_settings(PRIVE=PRIVE)
    def test_le_dossier_prive_n_est_pas_servi_par_media(self):
        from django.core.files.base import ContentFile

        u = creer_membre(email="prive2@example.com")
        u.profil.carte.save("carte.jpg", ContentFile(b"jpeg-fake"), save=True)
        chemin = u.profil.carte.name
        self.assertIn("cartes/", chemin)
        stockage = u.profil.carte.storage
        if isinstance(stockage, FileSystemStorage):
            self.assertNotIn(str(stockage.location), str(settings.MEDIA_ROOT))
            self.assertEqual(stockage.base_url, "/interdit/")

    def test_en_production_le_stockage_prive_est_configure(self):
        # En production (S3 configuré), le stockage « privé » existe et n'expose pas d'URL publique.
        with override_settings(
            AWS_ENDPOINT_URL_S3="https://s3.example.com", AWS_ACCESS_KEY_ID="k", AWS_SECRET_ACCESS_KEY="s",
            STORAGES={
                "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                "prive": {
                    "BACKEND": "storages.backends.s3.S3Storage",
                    "OPTIONS": {
                        "endpoint_url": "https://s3.example.com", "access_key": "k", "secret_key": "s",
                        "bucket_name": "cartes-etudiants", "default_acl": None,
                    },
                },
            },
        ):
            stockage = storages["prive"]
            # querystring_auth actif (valeur par défaut) : URLs signées, jamais publiques.
            self.assertNotEqual(stockage.querystring_auth, False)
            self.assertEqual(stockage.bucket_name, "cartes-etudiants")
            self.assertIsNone(stockage.default_acl)
