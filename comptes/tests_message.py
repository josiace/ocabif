from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import CanalVerification, DemandeVerification
from .testutils import creer_membre


def canaux():
    CanalVerification.objects.create(type="whatsapp", operateur="orange", numero="70 11 22 33", ordre=1)
    CanalVerification.objects.create(type="whatsapp", operateur="malitel", numero="+223 20 11 22 33", ordre=2)
    CanalVerification.objects.create(type="sms", operateur="orange", numero="70 11 22 33", ordre=3)
    CanalVerification.objects.create(type="sms", operateur="malitel", numero="76 11 22 33", ordre=4, actif=False)


class CanalTests(TestCase):
    def test_numero_normalise_et_liens(self):
        canaux()
        wa = CanalVerification.objects.get(type="whatsapp", operateur="orange")
        self.assertEqual(wa.numero, "+22370112233")
        self.assertTrue(wa.lien("Code OCA-1").startswith("https://wa.me/22370112233?text=Code%20OCA-1"))
        sms = CanalVerification.objects.get(type="sms", operateur="orange")
        self.assertEqual(sms.lien("a b"), "sms:+22370112233?&body=a%20b")
        self.assertEqual(wa.numero_affiche, "+223 70 11 22 33")


class DemandeTests(TestCase):
    def setUp(self):
        self.u = creer_membre("a@x.ml", verifie=False) if "verifie" in creer_membre.__code__.co_varnames else creer_membre("a@x.ml")
        self.u.profil.telephone_verifie = False
        self.u.profil.save()
        self.client.force_login(self.u)

    def test_sans_canal_rien_a_demander(self):
        r = self.client.get(reverse("comptes:verification"))
        self.assertFalse(r.context["message_disponible"])

    def test_demande_et_affichage_des_canaux_actifs(self):
        canaux()
        r = self.client.post(reverse("comptes:verification"), {"etape": "demander_message"}, follow=True)
        d = DemandeVerification.objects.get(utilisateur=self.u)
        self.assertRegex(d.code, r"^OCA-\d{6}$")
        self.assertContains(r, d.code)
        self.assertEqual(len(r.context["canaux_whatsapp"]), 2)  # le canal inactif est masqué
        self.assertEqual(len(r.context["canaux_sms"]), 1)
        # une seconde demande réutilise la première
        self.client.post(reverse("comptes:verification"), {"etape": "demander_message"})
        self.assertEqual(DemandeVerification.objects.count(), 1)

    def test_plafond_journalier(self):
        canaux()
        for _ in range(5):
            DemandeVerification.objects.create(utilisateur=self.u, code="OCA-000000", telephone=self.u.profil.telephone,
                                               statut="refusee", expire_le=timezone.now() - timedelta(hours=1))
        self.assertIsNone(DemandeVerification.emettre(self.u))

    def test_confirmation_par_le_staff(self):
        canaux()
        d = DemandeVerification.emettre(self.u)
        staff = creer_membre("s@x.ml")
        staff.is_staff = True
        staff.save()
        self.client.force_login(staff)
        r = self.client.get(reverse("comptes:gestion_telephones"), {"q": d.code})
        self.assertContains(r, d.code)
        self.client.post(reverse("comptes:confirmer_telephone", args=[d.pk]))
        d.refresh_from_db(); self.u.profil.refresh_from_db()
        self.assertEqual(d.statut, "confirmee")
        self.assertTrue(self.u.profil.telephone_verifie)
        self.assertEqual(len(mail.outbox), 1)

    def test_numero_change_entre_temps(self):
        canaux()
        d = DemandeVerification.emettre(self.u)
        self.u.profil.telephone = "+22376000000"; self.u.profil.save()
        staff = creer_membre("s@x.ml"); staff.is_staff = True; staff.save()
        self.client.force_login(staff)
        self.client.post(reverse("comptes:confirmer_telephone", args=[d.pk]))
        self.u.profil.refresh_from_db(); d.refresh_from_db()
        self.assertFalse(self.u.profil.telephone_verifie)
        self.assertEqual(d.statut, "refusee")

    def test_demande_expiree_non_confirmable(self):
        canaux()
        d = DemandeVerification.emettre(self.u)
        DemandeVerification.objects.filter(pk=d.pk).update(expire_le=timezone.now() - timedelta(minutes=1))
        staff = creer_membre("s@x.ml"); staff.is_staff = True; staff.save()
        self.client.force_login(staff)
        self.client.post(reverse("comptes:confirmer_telephone", args=[d.pk]))
        self.u.profil.refresh_from_db()
        self.assertFalse(self.u.profil.telephone_verifie)

    def test_membre_ordinaire_refuse_a_la_gestion(self):
        self.assertNotEqual(self.client.get(reverse("comptes:gestion_telephones")).status_code, 200)
