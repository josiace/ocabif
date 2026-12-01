from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse


def notifier_nouveau_message(message):
    """E-mail au destinataire — une seule fois tant qu'il n'a pas lu la conversation."""
    destinataire = message.destinataire
    if not destinataire or not destinataire.email:
        return
    deja_en_attente = message.conversation.messages.filter(
        destinataire=destinataire, lu=False
    ).exclude(pk=message.pk).exists()
    if deja_en_attente:
        return
    lien = settings.SITE_URL + reverse("messagerie:conversation", kwargs={"pk": message.conversation_id})
    nom = message.expediteur.profil.nom_public if message.expediteur else "Quelqu'un"
    send_mail(
        subject=f"Nouveau message sur Ocabif à propos de « {message.conversation.annonce.titre} »",
        message=(
            f"Bonjour {destinataire.first_name or ''},\n\n"
            f"{nom} vous a écrit à propos de « {message.conversation.annonce.titre} ».\n"
            f"Répondez ici : {lien}\n\n— L'équipe Ocabif"
        ),
        from_email=None,
        recipient_list=[destinataire.email],
        fail_silently=True,
    )
