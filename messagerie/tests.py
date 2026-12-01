from django.core import mail
from django.test import TestCase
from django.urls import reverse

from comptes.testutils import creer_annonce, creer_membre

from .models import Conversation, Message


class MessagerieTests(TestCase):
    def setUp(self):
        self.vendeur = creer_membre(prenom="Moussa", nom="Traoré")
        self.acheteur = creer_membre(prenom="Awa", nom="Sidibé")
        self.annonce = creer_annonce(self.vendeur)

    def demarrer(self, user=None, texte="Bonjour, c'est encore disponible ?"):
        self.client.force_login(user or self.acheteur)
        return self.client.post(reverse("messagerie:demarrer", args=[self.annonce.pk]), {"texte": texte})

    def test_demarrer_cree_conversation_et_message(self):
        r = self.demarrer()
        conv = Conversation.objects.get()
        self.assertRedirects(r, conv.get_absolute_url())
        message = conv.messages.get()
        self.assertEqual((message.expediteur, message.destinataire, message.lu), (self.acheteur, self.vendeur, False))

    def test_une_seule_conversation_par_acheteur_et_annonce(self):
        self.demarrer()
        self.demarrer(texte="Un second message")
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 2)

    def test_pas_de_message_a_soi_meme_ni_sans_verification(self):
        self.demarrer(self.vendeur)
        self.assertEqual(Conversation.objects.count(), 0)
        self.demarrer(creer_membre(verifie=False))
        self.assertEqual(Conversation.objects.count(), 0)

    def test_message_vide_refuse(self):
        self.demarrer(texte="   ")
        self.assertEqual(Conversation.objects.count(), 0)

    def test_non_lu_puis_lu_a_l_ouverture(self):
        self.demarrer()
        self.client.force_login(self.vendeur)
        self.assertContains(self.client.get(reverse("messagerie:liste")), 'class="pastille"')
        conv = Conversation.objects.get()
        self.client.get(conv.get_absolute_url())
        self.assertFalse(Message.objects.filter(lu=False).exists())

    def test_notification_email_une_seule_fois_tant_que_non_lu(self):
        self.demarrer()
        self.demarrer(texte="Second message")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.vendeur.email])

    def test_seuls_les_participants_accedent(self):
        self.demarrer()
        conv = Conversation.objects.get()
        self.client.force_login(creer_membre())
        self.assertEqual(self.client.get(conv.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(reverse("messagerie:nouveaux", args=[conv.pk])).status_code, 404)

    def test_repondre_et_polling(self):
        self.demarrer()
        conv = Conversation.objects.get()
        premier = conv.messages.first()
        self.client.force_login(self.vendeur)
        self.client.post(conv.get_absolute_url(), {"texte": "Oui, toujours dispo !"})
        self.client.force_login(self.acheteur)
        r = self.client.get(reverse("messagerie:nouveaux", args=[conv.pk]), {"apres": premier.pk})
        data = r.json()
        self.assertEqual(data["nombre"], 1)
        self.assertIn("toujours dispo", data["html"])
        self.assertTrue(data["ouverte"])

    def test_conversation_fermee_n_accepte_plus_de_messages(self):
        self.demarrer()
        conv = Conversation.objects.get()
        conv.fermer(Conversation.MOTIF_VENDU, "Vendu")
        self.client.force_login(self.acheteur)
        self.client.post(conv.get_absolute_url(), {"texte": "Et maintenant ?"})
        self.assertEqual(conv.messages.filter(est_systeme=False).count(), 1)

    def test_on_ne_contacte_pas_une_annonce_vendue(self):
        from annonces.models import Annonce
        Annonce.objects.filter(pk=self.annonce.pk).update(statut=Annonce.VENDUE)
        self.demarrer()
        self.assertEqual(Conversation.objects.count(), 0)

    def test_limitation_du_debit(self):
        from django.test import override_settings
        with override_settings(MESSAGES_MAX_PAR_MINUTE=2):
            for i in range(4):
                self.demarrer(texte=f"Message {i}")
        self.assertEqual(Message.objects.count(), 2)
