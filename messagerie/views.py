from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from annonces.models import Annonce
from comptes.decorators import membre_actif_requis, telephone_requis

from .models import Conversation, Message
from .notifications import notifier_nouveau_message


def _texte_valide(request):
    texte = (request.POST.get("texte") or "").strip()
    if not texte:
        messages.error(request, "Écrivez un message avant d'envoyer.")
        return None
    if len(texte) > 2000:
        messages.error(request, "Message trop long (2000 caractères maximum).")
        return None
    return texte


def _trop_de_messages(utilisateur):
    depuis = timezone.now() - timedelta(minutes=1)
    return Message.objects.filter(expediteur=utilisateur, date__gte=depuis).count() >= settings.MESSAGES_MAX_PAR_MINUTE


def _envoyer(conversation, expediteur, texte):
    message = Message.objects.create(
        conversation=conversation, expediteur=expediteur, destinataire=conversation.autre(expediteur), texte=texte,
    )
    Conversation.objects.filter(pk=conversation.pk).update(derniere_activite=message.date)
    notifier_nouveau_message(message)
    return message


def _conversation_du_participant(request, pk):
    conversation = get_object_or_404(Conversation.objects.select_related("annonce__vendeur__profil", "acheteur__profil"), pk=pk)
    if request.user.pk not in (conversation.acheteur_id, conversation.annonce.vendeur_id):
        raise Http404
    return conversation


@login_required
def liste(request):
    conversations = (
        Conversation.objects.filter(Q(acheteur=request.user) | Q(annonce__vendeur=request.user))
        .select_related("annonce__vendeur__profil", "acheteur__profil")
        .prefetch_related("annonce__photos")
        .annotate(non_lus=Count("messages", filter=Q(messages__destinataire=request.user, messages__lu=False)))
    )
    return render(request, "messagerie/liste.html", {"conversations": conversations, "meta_title": "Mes messages"})


@telephone_requis
@require_POST
def demarrer(request, annonce_pk):
    """Premier message d'un acheteur depuis la page d'une annonce."""
    annonce = get_object_or_404(Annonce.objects.select_related("vendeur__profil"), pk=annonce_pk)
    if annonce.vendeur_id == request.user.pk:
        messages.info(request, "C'est votre propre annonce.")
        return redirect(annonce.get_absolute_url())
    if not annonce.est_publiee:
        messages.info(request, "Cette annonce n'est plus disponible.")
        return redirect(annonce.get_absolute_url())
    if annonce.vendeur.profil.suspendu or annonce.vendeur.profil.annonces_masquees:
        messages.info(request, "Ce vendeur est momentanément indisponible.")
        return redirect(annonce.get_absolute_url())
    texte = _texte_valide(request)
    if texte is None:
        return redirect(annonce.get_absolute_url())
    if _trop_de_messages(request.user):
        messages.warning(request, "Doucement : trop de messages en peu de temps.")
        return redirect(annonce.get_absolute_url())

    conversation, _ = Conversation.objects.get_or_create(annonce=annonce, acheteur=request.user)
    if conversation.est_ouverte:
        _envoyer(conversation, request.user, texte)
    else:
        messages.info(request, "Cette discussion est fermée.")
    return redirect(conversation)


@login_required
def conversation(request, pk):
    conv = _conversation_du_participant(request, pk)
    if request.method == "POST":
        if not request.user.profil.peut_ecrire:
            messages.error(request, "Votre compte ne peut pas envoyer de message pour le moment.")
        elif not conv.est_ouverte:
            messages.info(request, "Cette discussion est fermée.")
        else:
            texte = _texte_valide(request)
            if texte and _trop_de_messages(request.user):
                messages.warning(request, "Doucement : trop de messages en peu de temps.")
            elif texte:
                _envoyer(conv, request.user, texte)
        return redirect(conv)

    conv.messages.filter(destinataire=request.user, lu=False).update(lu=True)
    liste_messages = list(conv.messages.select_related("expediteur__profil"))
    return render(request, "messagerie/conversation.html", {
        "conversation": conv, "messages_liste": liste_messages,
        "autre": conv.autre(request.user), "est_vendeur": request.user.pk == conv.annonce.vendeur_id,
        "dernier_id": liste_messages[-1].pk if liste_messages else 0,
        "peut_reprendre": (
            not conv.est_ouverte and conv.motif_fermeture == Conversation.MOTIF_VENDU
            and conv.annonce.est_publiee and request.user.pk == conv.acheteur_id
        ),
        "meta_title": f"Discussion — {conv.annonce.titre}",
    })


@login_required
@require_GET
def nouveaux(request, pk):
    """Rafraîchissement régulier (polling) : renvoie les messages arrivés depuis `apres`."""
    conv = _conversation_du_participant(request, pk)
    try:
        apres = int(request.GET.get("apres", 0))
    except ValueError:
        apres = 0
    nouveaux_messages = list(conv.messages.filter(pk__gt=apres).select_related("expediteur__profil"))
    conv.messages.filter(pk__gt=apres, destinataire=request.user, lu=False).update(lu=True)
    html = render_to_string("messagerie/_messages.html", {"messages_liste": nouveaux_messages, "request": request}, request=request)
    return JsonResponse({
        "html": html, "dernier": nouveaux_messages[-1].pk if nouveaux_messages else apres,
        "ouverte": conv.est_ouverte, "nombre": len(nouveaux_messages),
    })


@membre_actif_requis
@require_POST
def rouvrir(request, pk):
    """L'acheteur accepte de reprendre une discussion fermée parce que la vente a été annulée."""
    conv = _conversation_du_participant(request, pk)
    if (
        request.user.pk == conv.acheteur_id and not conv.est_ouverte
        and conv.motif_fermeture == Conversation.MOTIF_VENDU and conv.annonce.est_publiee
    ):
        conv.rouvrir()
        messages.success(request, "Discussion rouverte.")
    return redirect(conv)
