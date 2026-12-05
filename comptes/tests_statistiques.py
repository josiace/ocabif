"""Tests des barres d'activité de la page Gestion (réservé au staff)."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from comptes.models import Profil
from comptes.statistiques import activite_30_jours
from comptes.testutils import creer_annonce, creer_membre


class Activite30JoursTests(TestCase):
    def test_structure_des_series_et_barres(self):
        activite = activite_30_jours()
        self.assertEqual(activite["jours"], 30)
        self.assertEqual(len(activite["series"]), 4)
        self.assertIsNotNone(activite["debut"])
        self.assertEqual(activite["fin"], timezone.localdate())
        for serie in activite["series"]:
            self.assertEqual(len(serie["valeurs"]), 30)
            self.assertEqual(len(serie["barres"]), 30)
            self.assertEqual(serie["total"], sum(serie["valeurs"]))
            self.assertEqual(serie["maximum"], max(serie["valeurs"] + [0]))
            for rect in serie["barres"]:
                self.assertIn("x", rect)
                self.assertIn("y", rect)
                self.assertIn("h", rect)

    def test_compte_les_evenements_du_jour(self):
        membre = creer_membre(email="stats@example.com", verifie=False)
        creer_annonce(membre)
        profil = membre.profil
        profil.telephone_verifie = True
        profil.date_confirmation_telephone = timezone.now()
        profil.save(update_fields=["telephone_verifie", "date_confirmation_telephone"])
        activite = activite_30_jours()
        par_cle = {s["cle"]: s for s in activite["series"]}
        self.assertEqual(par_cle["annonces"]["total"], 1)
        self.assertEqual(par_cle["inscriptions"]["total"], 1)
        self.assertEqual(par_cle["confirmations"]["total"], 1)
        self.assertEqual(par_cle["ventes"]["total"], 0)
        self.assertEqual(par_cle["annonces"]["valeurs"][-1], 1)
        self.assertEqual(par_cle["annonces"]["valeurs"][0], 0)

    def test_les_vieux_evenements_ne_comptent_pas(self):
        from annonces.models import Annonce

        membre = creer_membre(email="ancien@example.com")
        Profil.objects.filter(pk=membre.profil.pk).update(
            date_inscription=timezone.now() - timedelta(days=45)
        )
        annonce = creer_annonce(membre)
        Annonce.objects.filter(pk=annonce.pk).update(
            date_publication=timezone.now() - timedelta(days=45)
        )
        activite = activite_30_jours()
        par_cle = {s["cle"]: s for s in activite["series"]}
        self.assertEqual(par_cle["annonces"]["total"], 0)
        self.assertEqual(par_cle["inscriptions"]["total"], 0)

    def test_staff_exclu_des_inscriptions_et_confirmations(self):
        staff = creer_membre(email="equipe-staff@example.com", staff=True)
        profil = staff.profil
        profil.telephone_verifie = True
        profil.date_confirmation_telephone = timezone.now()
        profil.save(update_fields=["telephone_verifie", "date_confirmation_telephone"])
        activite = activite_30_jours()
        par_cle = {s["cle"]: s for s in activite["series"]}
        self.assertEqual(par_cle["inscriptions"]["total"], 0)
        self.assertEqual(par_cle["confirmations"]["total"], 0)

    def test_serie_vide_marquee_vide(self):
        activite = activite_30_jours()
        for serie in activite["series"]:
            self.assertTrue(serie["vide"])
            self.assertEqual(serie["total"], 0)


class PageGestionActiviteTests(TestCase):
    def test_staff_voit_les_barres(self):
        staff = creer_membre("staff-stats@example.com", staff=True)
        self.client.force_login(staff)
        r = self.client.get(reverse("comptes:gestion"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "30 derniers jours")
        self.assertContains(r, "<svg")
        self.assertContains(r, "<rect")
        self.assertContains(r, "Annonces publiées")

    def test_attributs_rect_non_localises(self):
        """Sous LANGUAGE_CODE fr, x/y/h doivent rester des points : aucune virgule décimale dans les <rect>."""
        import re

        staff = creer_membre("staff-rect@example.com", staff=True)
        creer_annonce(staff)
        self.client.force_login(staff)
        r = self.client.get(reverse("comptes:gestion"))
        self.assertEqual(r.status_code, 200)
        rect = re.findall(r"<rect\b[^>]*>", r.content.decode())
        self.assertTrue(rect, "au moins une barre doit être rendue")
        for balise in rect:
            self.assertNotIn(",", balise, f"attribut localisé : {balise}")

    def test_serie_vide_affiche_aucune_activite(self):
        staff = creer_membre("staff-vide@example.com", staff=True)
        self.client.force_login(staff)
        r = self.client.get(reverse("comptes:gestion"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Aucune activité")

    def test_dates_debut_et_fin_affichees(self):
        staff = creer_membre("staff-dates@example.com", staff=True)
        self.client.force_login(staff)
        r = self.client.get(reverse("comptes:gestion"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "au ")

    def test_non_staff_redirige(self):
        membre = creer_membre("simple-stats@example.com")
        self.client.force_login(membre)
        r = self.client.get(reverse("comptes:gestion"))
        self.assertNotEqual(r.status_code, 200)


class DateConfirmationTests(TestCase):
    def test_date_renseignee_a_la_confirmation_par_lequipe(self):
        from comptes.models import DemandeVerification

        membre = creer_membre(verifie=False)
        demande = DemandeVerification.emettre(membre)
        staff = creer_membre(email="equipe-date@example.com", staff=True)
        demande.confirmer(staff)
        profil = Profil.objects.get(pk=membre.profil.pk)
        self.assertIsNotNone(profil.date_confirmation_telephone)

    def test_admin_valider_renseigne_la_date(self):
        from django.contrib import admin as dj_admin
        from django.contrib.auth.models import AnonymousUser
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.test import RequestFactory

        staff_user = creer_membre(email="admin-date@example.com", staff=True)
        membre = creer_membre()
        profil = membre.profil
        profil.telephone_verifie = True
        profil.save(update_fields=["telephone_verifie"])
        modele_admin = dj_admin.site._registry[Profil]
        requete = RequestFactory().post("/")
        requete.user = AnonymousUser()
        setattr(requete, "session", {})
        setattr(requete, "_messages", FallbackStorage(requete))
        modele_admin.valider(requete, Profil.objects.filter(pk=profil.pk))
        profil.refresh_from_db()
        self.assertIsNotNone(profil.date_confirmation_telephone)
