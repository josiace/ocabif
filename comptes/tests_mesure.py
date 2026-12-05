"""Tests de la mesure d'audience et de l'envoi à Growth Copilot (réseau simulé)."""
import json
import time
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from annonces.models import Annonce
from comptes import mesure
from comptes.models import DemandeVerification, EvenementGrowth, VisiteJour

from .testutils import creer_annonce, creer_membre, image_test

MOT_DE_PASSE = "motdepasse-solide-42"
NAVIGATEUR = {"HTTP_USER_AGENT": "Mozilla/5.0 (Linux; Android 13) Chrome/120 Mobile"}


def cookie_utm(jours=0, source="insta", contenu="bio", campagne="rentree"):
    date = (timezone.localdate() - timedelta(days=jours)).isoformat()
    return {"ocutm": json.dumps({"s": source, "c": contenu, "k": campagne, "d": date})}


class VisitesTests(TestCase):
    def test_une_visite_par_session_et_par_jour(self):
        c = self.client
        c.get("/", **NAVIGATEUR)
        c.get("/", **NAVIGATEUR)
        self.assertEqual(VisiteJour.objects.count(), 1)
        self.assertEqual(VisiteJour.objects.first().total, 1)

    def test_source_utm_puis_referent_puis_direct(self):
        c1 = self.client_class()
        c1.get("/", {"utm_source": "Insta"}, **NAVIGATEUR)
        c2 = self.client_class()
        c2.get("/", HTTP_REFERER="https://www.google.com/recherche", **NAVIGATEUR)
        c3 = self.client_class()
        c3.get("/", **NAVIGATEUR)
        sources = {v.source: v.total for v in VisiteJour.objects.all()}
        self.assertEqual(sources, {"insta": 1, "google.com": 1, "direct": 1})

    def test_robots_apercus_et_outils_exclus(self):
        for agent in ("Googlebot/2.1", "WhatsApp/2.23 facebookexternalhit", "curl/8.0"):
            c = self.client_class()
            c.get("/", HTTP_USER_AGENT=agent)
        self.assertEqual(VisiteJour.objects.count(), 0)

    def test_staff_sante_et_statiques_exclus(self):
        staff = creer_membre(staff=True)
        self.client.force_login(staff)
        self.client.get("/", **NAVIGATEUR)
        self.assertEqual(VisiteJour.objects.count(), 0)
        c = self.client_class()
        c.get("/sante/", **NAVIGATEUR)
        c.get("/static/css/style.css", **NAVIGATEUR)
        c.get("/media/photos/x.jpg", **NAVIGATEUR)
        c.get("/gestion/", **NAVIGATEUR)
        self.assertEqual(VisiteJour.objects.count(), 0)

    def test_source_nettoyee_et_bornee(self):
        c = self.client_class()
        sale = "Insta<SCRIPT>!!" + "x" * 200
        c.get("/", {"utm_source": sale}, **NAVIGATEUR)
        source = VisiteJour.objects.first().source
        self.assertEqual(source, ("instascriptx" + "x" * 200)[:settings.VISITE_SOURCE_MAX])
        self.assertLessEqual(len(source), settings.VISITE_SOURCE_MAX)


class AttributionTests(TestCase):
    def test_cookie_rattache_a_l_inscription(self):
        for cle, valeur in cookie_utm().items():
            self.client.cookies[cle] = valeur
        reponse = self.client.post(reverse("comptes:inscription"), {
            "first_name": "Fatou", "last_name": "Traore", "email": "fatou@example.com",
            "telephone": "70 11 22 33", "faculte": "FMOS",
            "password1": MOT_DE_PASSE, "password2": MOT_DE_PASSE, "accepte": "on",
        }, **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 302)
        profil = self.client.session and None  # la session a changé après login
        from comptes.models import Profil
        p = Profil.objects.get(utilisateur__email="fatou@example.com")
        self.assertEqual(p.source_inscription, "insta")
        self.assertEqual(p.contenu_inscription, "bio")
        self.assertEqual(p.campagne_inscription, "rentree")

    def test_cookie_perime_ou_absent_ne_rien_rattache(self):
        for cle, valeur in cookie_utm(jours=31).items():
            self.client.cookies[cle] = valeur
        reponse = self.client.post(reverse("comptes:inscription"), {
            "first_name": "Moussa", "last_name": "Keita", "email": "moussa@example.com",
            "telephone": "76 44 55 66", "faculte": "FMOS",
            "password1": MOT_DE_PASSE, "password2": MOT_DE_PASSE, "accepte": "on",
        }, **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 302)
        from comptes.models import Profil
        p = Profil.objects.get(utilisateur__email="moussa@example.com")
        self.assertEqual(p.source_inscription, "")
        self.assertEqual(p.contenu_inscription, "")

    def test_middleware_pose_le_cookie_sur_utm(self):
        reponse = self.client.get("/", {"utm_source": "affiche", "utm_content": "campus", "utm_campaign": "rentree"}, **NAVIGATEUR)
        self.assertIn(settings.COOKIE_UTM, reponse.cookies)


class EvenementSignupTests(TestCase):
    def test_signup_a_la_confirmation_par_lequipe_et_sans_envoi_sans_config(self):
        membre = creer_membre(verifie=False)
        demande = DemandeVerification.emettre(membre)
        staff = creer_membre(email="equipe@example.com", staff=True)
        self.client.force_login(staff)
        with mock.patch.object(mesure, "_post") as faux_post:
            reponse = self.client.post(reverse("comptes:confirmer_telephone", args=[demande.pk]))
        self.assertEqual(reponse.status_code, 302)
        evenement = EvenementGrowth.objects.get()
        self.assertEqual(evenement.kind, "signup")
        self.assertEqual(evenement.statut, EvenementGrowth.EN_ATTENTE)
        faux_post.assert_not_called()  # sans GROWTH_URL/GROWTH_KEY, rien n'est envoyé
        membre.profil.refresh_from_db()
        self.assertTrue(membre.profil.telephone_verifie)

    def test_signup_par_code_de_secours(self):
        membre = creer_membre(verifie=False)
        demande = DemandeVerification.emettre(membre)
        staff = creer_membre(email="equipe2@example.com", staff=True)
        self.client.force_login(staff)
        reponse = self.client.post(reverse("comptes:confirmer_telephone", args=[demande.pk]))
        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(EvenementGrowth.objects.filter(kind="signup", utilisateur=membre).exists())


class EvenementAnnonceTests(TestCase):
    def test_annonce_seulement_a_la_premiere_publication(self):
        membre = creer_membre()
        brouillon = creer_annonce(membre, statut=Annonce.BROUILLON)
        brouillon.photos.create(image=image_test())
        self.client.force_login(membre)
        self.client.post(reverse("annonces:publier", args=[brouillon.pk]), **NAVIGATEUR)
        self.assertEqual(EvenementGrowth.objects.filter(kind="annonce").count(), 1)
        # deuxième publication : pas de nouvel événement
        autre = creer_annonce(membre, statut=Annonce.BROUILLON, titre="Second livre")
        autre.photos.create(image=image_test())
        self.client.post(reverse("annonces:publier", args=[autre.pk]), **NAVIGATEUR)
        self.assertEqual(EvenementGrowth.objects.filter(kind="annonce").count(), 1)
        # création déjà publiée (membre ayant déjà publié) : pas d'événement non plus
        creer_annonce(membre)
        self.assertEqual(EvenementGrowth.objects.filter(kind="annonce").count(), 1)


@override_settings(GROWTH_URL="https://growth.example", GROWTH_KEY="cle-test")
class EnvoiGrowthTests(TestCase):
    def test_envoi_reussi_marque_envoye(self):
        membre = creer_membre()
        membre.profil.contenu_inscription = "bio"
        membre.profil.save()
        evenement = mesure.enregistrer_evenement(membre, "signup")
        with mock.patch.object(mesure, "_post", return_value=(True, 200, "")) as faux_post:
            ok = mesure.envoyer_evenement(evenement)
        self.assertTrue(ok)
        evenement.refresh_from_db()
        self.assertEqual(evenement.statut, EvenementGrowth.ENVOYE)
        charge = faux_post.call_args[0][1]
        self.assertEqual(charge, {"key": "cle-test", "code": "bio", "kind": "signup", "event_id": evenement.event_id})

    def test_echec_avec_nouvelles_tentatives(self):
        membre = creer_membre()
        evenement = mesure.enregistrer_evenement(membre, "annonce")
        with mock.patch.object(mesure, "_post", return_value=(False, 500, "HTTP 500")):
            self.assertFalse(mesure.envoyer_evenement(evenement))
        evenement.refresh_from_db()
        self.assertEqual(evenement.statut, EvenementGrowth.ECHEC)
        self.assertEqual(evenement.tentatives, 1)
        self.assertIsNotNone(evenement.prochaine_tentative)
        self.assertGreater(evenement.prochaine_tentative, timezone.now() + timedelta(minutes=4))

    def test_bouton_renvoyer(self):
        membre = creer_membre()
        evenement = mesure.enregistrer_evenement(membre, "signup")
        evenement.statut = EvenementGrowth.ECHEC
        evenement.prochaine_tentative = timezone.now() + timedelta(hours=6)
        evenement.save()
        staff = creer_membre(email="equipe3@example.com", staff=True)
        self.client.force_login(staff)
        with mock.patch.object(mesure, "_post", return_value=(True, 200, "")), \
             mock.patch.object(mesure, "declencher_envoi", side_effect=lambda immediat=False: mesure.envoyer_en_attente()):
            reponse = self.client.post(reverse("comptes:renvoyer_evenement", args=[evenement.pk]))
        self.assertEqual(reponse.status_code, 302)
        evenement.refresh_from_db()
        self.assertEqual(evenement.statut, EvenementGrowth.ENVOYE)

    def test_bouton_tester_connexion(self):
        staff = creer_membre(staff=True)
        self.client.force_login(staff)
        with mock.patch.object(mesure.urlrequest, "urlopen") as faux:
            faux.return_value.__enter__.return_value.read.return_value = json.dumps({"ok": True, "projet": "ocabif"}).encode()
            reponse = self.client.post(reverse("comptes:tester_connexion"), **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 302)
        faux.assert_called_once()

    def test_sans_config_tester_connexion_previent(self):
        with override_settings(GROWTH_URL="", GROWTH_KEY=""):
            ok, message = mesure.tester_connexion()
        self.assertFalse(ok)
        self.assertIn("non configuré", message.lower())


class SeoCanoniqueTests(TestCase):
    def test_canonical_sans_parametres_utm(self):
        creer_membre()
        reponse = self.client.get("/annonces/", {"utm_source": "insta", "utm_content": "bio", "page": "2"}, **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 200)
        canonique = reponse.context["canonical"]
        self.assertNotIn("utm", canonique)
        self.assertNotIn("page=", canonique)


class SanteTests(TestCase):
    def test_sante_aucune_requete_sql(self):
        c = self.client_class()
        with self.assertNumQueries(0):
            reponse = c.get("/sante/", **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 200)

    @override_settings(GROWTH_URL="https://growth.example", GROWTH_KEY="cle-test")
    def test_sante_aucune_requete_sql_avec_growth(self):
        c = self.client_class()
        with self.assertNumQueries(0):
            reponse = c.get("/sante/", **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 200)

    @override_settings(GROWTH_URL="https://growth.example", GROWTH_KEY="cle-test")
    def test_sante_ne_declenche_aucun_envoi_ni_thread(self):
        c = self.client_class()
        with mock.patch.object(mesure.threading, "Thread", side_effect=AssertionError("thread")), \
             mock.patch.object(mesure, "a_envoyer", side_effect=AssertionError("base")), \
             mock.patch.object(mesure, "_post", side_effect=AssertionError("reseau")):
            reponse = c.get("/sante/", **NAVIGATEUR)
        self.assertEqual(reponse.status_code, 200)
        self.assertNotIn(settings.COOKIE_VISITE, reponse.cookies)
        self.assertNotIn(settings.COOKIE_UTM, reponse.cookies)


class PagesArriveeTests(TestCase):
    def test_inscription_et_connexion_comptees(self):
        c1 = self.client_class()
        c1.get("/inscription/", **NAVIGATEUR)
        c2 = self.client_class()
        c2.get("/connexion/", **NAVIGATEUR)
        self.assertEqual(VisiteJour.objects.count(), 1)  # même source « direct », compteur incrémenté
        self.assertEqual(VisiteJour.objects.first().total, 2)

    def test_404_redirection_et_fichiers_non_comptes(self):
        c = self.client_class()
        c.get("/page-inexistante/", **NAVIGATEUR)  # 404
        membre = creer_membre()
        self.client.force_login(membre)
        self.client.get("/connexion/", **NAVIGATEUR)  # redirection (déjà connecté)
        self.client.logout()
        c = self.client_class()
        for chemin in ("/robots.txt", "/sitemap.xml", "/sw.js", "/manifest.webmanifest"):
            c.get(chemin, **NAVIGATEUR)
        self.assertEqual(VisiteJour.objects.count(), 0)

    def test_deduplication_par_cookie_de_date(self):
        c = self.client
        c.get("/", **NAVIGATEUR)
        c.get("/", **NAVIGATEUR)
        self.assertEqual(VisiteJour.objects.count(), 1)
        self.assertEqual(c.cookies[settings.COOKIE_VISITE].value, timezone.localdate().isoformat())


class EvenementUniqueTests(TestCase):
    def test_un_seul_evenement_par_membre_et_par_type_a_vie(self):
        membre = creer_membre()
        premier = mesure.enregistrer_evenement(membre, "signup")
        second = mesure.enregistrer_evenement(membre, "signup")
        self.assertEqual(EvenementGrowth.objects.count(), 1)
        self.assertEqual(premier.pk, second.pk)
        self.assertEqual(premier.event_id, f"signup-{membre.pk}")
        autre = mesure.enregistrer_evenement(membre, "annonce")
        self.assertEqual(autre.event_id, f"annonce-{membre.pk}")
        self.assertEqual(EvenementGrowth.objects.count(), 2)

    def test_staff_jamais_compte(self):
        staff = creer_membre(staff=True)
        self.assertIsNone(mesure.enregistrer_evenement(staff, "signup"))
        self.assertFalse(EvenementGrowth.objects.exists())


@override_settings(GROWTH_URL="https://growth.example", GROWTH_KEY="cle-test")
@override_settings(GROWTH_URL="https://growth.example", GROWTH_KEY="cle-test")
class DeclenchementTests(TestCase):
    def setUp(self):
        super().setUp()
        mesure._derniere_verification = time.monotonic() + 3600  # pas d'envoi parasite
        # le thread d'arriere-plan d'un test precedent peut encore tenir le verrou
        for _ in range(200):
            if not mesure._verrou_envoi.locked():
                break
            time.sleep(0.05)

    @staticmethod
    def _thread_synchrone():
        """Remplace Thread par un executeur immediat (aucun vrai thread en test)."""
        def fabrique(target=None, daemon=None):
            class Faux:
                def start(inner):
                    target()
            return Faux()
        return mock.patch.object(mesure.threading, "Thread", side_effect=fabrique)

    def test_envoi_declenche_apres_commit(self):
        membre = creer_membre()
        # le patch de Thread doit rester actif quand les callbacks on_commit s'executent :
        # il est entre en premier et sort donc en dernier.
        with self._thread_synchrone(), mock.patch.object(mesure, "_post", return_value=(True, 200, "")) as faux_post:
            with self.captureOnCommitCallbacks(execute=False):
                mesure.enregistrer_evenement(membre, "signup")
            faux_post.assert_not_called()  # tant que la transaction n'est pas validee
            with self.captureOnCommitCallbacks(execute=True):
                mesure.enregistrer_evenement(membre, "annonce")
            faux_post.assert_called()

    def test_declenchement_n_interroge_pas_la_base_dans_le_thread_appelant(self):
        membre = creer_membre()
        mesure.enregistrer_evenement(membre, "signup")
        mesure._derniere_verification = None  # jamais vérifié : la vérification doit partir
        with self._thread_synchrone(), \
             mock.patch.object(mesure, "a_envoyer", return_value=False), \
             mock.patch.object(mesure, "_post", return_value=(True, 200, "")):
            with self.assertNumQueries(0):
                mesure.declencher_envoi()  # la verification de la file part en arriere-plan

    def test_premiere_verification_meme_sur_machine_fraichement_demarree(self):
        """monotonic() petit (machine fraîchement démarrée) : None = jamais vérifié, la vérification part."""
        with self._thread_synchrone() as faux_thread, \
             mock.patch.object(mesure.time, "monotonic", return_value=10.0), \
             mock.patch.object(mesure, "a_envoyer", return_value=False), \
             mock.patch.object(mesure, "_post", return_value=(True, 200, "")):
            mesure._derniere_verification = None
            mesure.declencher_envoi()
            self.assertEqual(mesure._derniere_verification, 10.0)
            self.assertEqual(faux_thread.call_count, 1)

    def test_limiteur_une_verification_par_5_minutes_par_processus(self):
        with self._thread_synchrone() as faux_thread, \
             mock.patch.object(mesure, "_post", return_value=(True, 200, "")):
            mesure._derniere_verification = None
            self.assertTrue(mesure.config_ok(), "config_growth")
            self.assertFalse(mesure._verrou_envoi.locked(), "verrou")
            mesure.declencher_envoi()
            premier = mesure._derniere_verification
            mesure.declencher_envoi()  # dans l'intervalle : rien ne part
            self.assertEqual(mesure._derniere_verification, premier)
            self.assertEqual(faux_thread.call_count, 1)
            mesure.declencher_envoi(immediat=True)  # apres un enregistrement : ca part
            self.assertEqual(faux_thread.call_count, 2)
