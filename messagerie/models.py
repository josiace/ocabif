from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Conversation(models.Model):
    """Une discussion entre un acheteur et le vendeur, à propos d'UNE annonce."""

    OUVERTE, FERMEE = "ouverte", "fermee"
    MOTIF_VENDU = "objet_vendu"
    MOTIF_SUSPENDU = "annonce_suspendue"

    annonce = models.ForeignKey("annonces.Annonce", on_delete=models.CASCADE, related_name="conversations")
    acheteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations_achat")
    statut = models.CharField(max_length=8, default=OUVERTE, choices=[(OUVERTE, "Ouverte"), (FERMEE, "Fermée")], db_index=True)
    motif_fermeture = models.CharField(max_length=20, blank=True)
    date_creation = models.DateTimeField(auto_now_add=True)
    derniere_activite = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-derniere_activite"]
        constraints = [
            models.UniqueConstraint(fields=["annonce", "acheteur"], name="une_conversation_par_acheteur_et_annonce")
        ]

    def __str__(self):
        return f"Conversation #{self.pk} — {self.annonce.titre}"

    def get_absolute_url(self):
        return reverse("messagerie:conversation", kwargs={"pk": self.pk})

    @property
    def vendeur(self):
        return self.annonce.vendeur

    @property
    def est_ouverte(self):
        return self.statut == self.OUVERTE

    def participants(self):
        return (self.acheteur, self.annonce.vendeur)

    def autre(self, utilisateur):
        return self.annonce.vendeur if utilisateur.pk == self.acheteur_id else self.acheteur

    def fermer(self, motif, message=None, notifier=None):
        """Ferme la conversation et poste un message système (visible de `notifier`)."""
        self.statut = self.FERMEE
        self.motif_fermeture = motif
        self.save(update_fields=["statut", "motif_fermeture"])
        if message:
            self.ajouter_message_systeme(message, notifier=notifier)

    def rouvrir(self):
        self.statut = self.OUVERTE
        self.motif_fermeture = ""
        self.save(update_fields=["statut", "motif_fermeture"])

    def ajouter_message_systeme(self, texte, notifier=None):
        """Message automatique. `notifier` = utilisateur qui verra un badge « non lu »."""
        message = Message.objects.create(
            conversation=self, expediteur=None, destinataire=notifier, texte=texte,
            est_systeme=True, lu=notifier is None,
        )
        Conversation.objects.filter(pk=self.pk).update(derniere_activite=message.date)
        return message


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    expediteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="messages_envoyes")
    destinataire = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="messages_recus")
    texte = models.TextField(max_length=2000)
    est_systeme = models.BooleanField(default=False)
    date = models.DateTimeField(default=timezone.now)
    lu = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["date", "id"]

    def __str__(self):
        return f"{self.texte[:40]}"
