"""Tests des courbes statistiques de la page Gestion (réservé au staff)."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from comptes.models import DemandeVerification
from comptes.statistiques import courbes_30_jours
from comptes.testutils import creer_annonce, creer_membre


class Courbes30JoursTests(TestCase):
    def test_structure_des_series(self):
        courbes = courbes_30_jours()
        self.assertEqual(courbes["jours"], 30)
        self.assertEqual(len(courbes["series"]), 4)
        for serie in courbes["series"]:
            self.assertEqual(len(serie["valeurs"]), 30)
            self.assertEqual(serie["total"], sum(serie["valeurs"]))
            self.assertIn(",", serie["points"])  # au moins un point SVG

    def test_compte_les_evenements_du_jour(self):
        membre = creer_membre(email="stats@example.com", verifie=False)
        creer_annonce(membre)
        DemandeVerification.objects.create(
            utilisateur=membre, code="OCA-123456", telephone=membre.profil.telephone,
            statut=DemandeVerification.CONFIRMEE, traite_le=timezone.now(),
            expire_le=timezone.now() + timedelta(hours=2),
        )
        courbes = courbes_30_jours()
        par_cle = {s["cle"]: s for s in courbes["series"]}
        self.assertEqual(par_cle["annonces"]["total"], 1)
        self.assertEqual(par_cle["inscriptions"]["total"], 1)
        self.assertEqual(par_cle["confirmations"]["total"], 1)
        self.assertEqual(par_cle["ventes"]["total"], 0)
        self.assertEqual(par_cle["annonces"]["valeurs"][-1], 1)
        self.assertEqual(par_cle["annonces"]["valeurs"][0], 0)

    def test_les_vieux_evenements_ne_comptent_pas(self):
        from annonces.models import Annonce

        membre = creer_membre(email="ancien@example.com")
        Profil_membre = membre.profil
        from django.db.models import F

        from comptes.models import Profil

        Profil.objects.filter(pk=Profil_membre.pk).update(
            date_inscription=timezone.now() - timedelta(days=45)
        )
        annonce = creer_annonce(membre)
        Annonce.objects.filter(pk=annonce.pk).update(
            date_publication=timezone.now() - timedelta(days=45)
        )
        courbes = courbes_30_jours()
        par_cle = {s["cle"]: s for s in courbes["series"]}
        self.assertEqual(par_cle["annonces"]["total"], 0)
        self.assertEqual(par_cle["inscriptions"]["total"], 0)


class PageGestionCourbesTests(TestCase):
    def test_staff_voit_les_courbes(self):
        staff = creer_membre("staff-stats@example.com", staff=True)
        self.client.force_login(staff)
        r = self.client.get(reverse("comptes:gestion"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "30 derniers jours")
        self.assertContains(r, "<svg")
        self.assertContains(r, "Annonces publiées")

    def test_non_staff_redirige(self):
        membre = creer_membre("simple-stats@example.com")
        self.client.force_login(membre)
        r = self.client.get(reverse("comptes:gestion"))
        self.assertNotEqual(r.status_code, 200)
