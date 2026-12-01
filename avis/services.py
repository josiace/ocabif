"""Règles métier des ventes et des avis (toutes les opérations sensibles sont atomiques)."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.utils import timezone

from annonces.models import Annonce
from messagerie.models import Conversation

from .models import Avis, Vente


class ErreurVente(Exception):
    """Erreur affichable à l'utilisateur."""


def _fermer_autres_conversations(annonce, sauf=None):
    ouvertes = annonce.conversations.filter(statut=Conversation.OUVERTE)
    if sauf is not None:
        ouvertes = ouvertes.exclude(pk=sauf.pk)
    for conversation in ouvertes:
        conversation.fermer(
            Conversation.MOTIF_VENDU,
            "Cet objet a été vendu. Cette discussion est fermée — découvrez d'autres annonces similaires.",
            notifier=conversation.acheteur,
        )


@transaction.atomic
def enregistrer_vente(annonce, acheteur):
    """Le vendeur marque l'annonce « vendue » à `acheteur` (qui a discuté avec lui)."""
    annonce = Annonce.objects.select_for_update().get(pk=annonce.pk)
    if annonce.statut != Annonce.PUBLIEE:
        raise ErreurVente("Seule une annonce en ligne peut être marquée comme vendue.")
    if acheteur.pk == annonce.vendeur_id:
        raise ErreurVente("Vous ne pouvez pas être votre propre acheteur.")
    conversation = Conversation.objects.filter(annonce=annonce, acheteur=acheteur).first()
    if conversation is None:
        raise ErreurVente("Cette personne n'a pas discuté avec vous à propos de cette annonce.")

    vente = Vente.objects.create(annonce=annonce, vendeur=annonce.vendeur, acheteur=acheteur)
    annonce.statut = Annonce.VENDUE
    annonce.date_vente = vente.date
    annonce.save(update_fields=["statut", "date_vente", "date_modification", "slug"])

    _fermer_autres_conversations(annonce, sauf=conversation)
    if not conversation.est_ouverte:
        conversation.rouvrir()
    conversation.ajouter_message_systeme(
        "Le vendeur a confirmé la vente. Une fois l'objet remis, vous pouvez chacun laisser un avis.",
        notifier=acheteur,
    )
    return vente


@transaction.atomic
def vendre_ailleurs(annonce):
    """Vendu hors plateforme : l'annonce est fermée, aucun avis n'est possible."""
    annonce = Annonce.objects.select_for_update().get(pk=annonce.pk)
    if annonce.statut != Annonce.PUBLIEE:
        raise ErreurVente("Seule une annonce en ligne peut être marquée comme vendue.")
    annonce.statut = Annonce.VENDUE
    annonce.date_vente = timezone.now()
    annonce.save(update_fields=["statut", "date_vente", "date_modification", "slug"])
    _fermer_autres_conversations(annonce)


@transaction.atomic
def annuler_vente(annonce):
    """La vente tombe à l'eau : l'annonce repasse en ligne.

    Les autres acheteurs ne sont PAS ré-inscrits automatiquement : ils reçoivent un message
    et peuvent choisir de reprendre la discussion (bouton « Reprendre »).
    """
    annonce = Annonce.objects.select_for_update().get(pk=annonce.pk)
    if annonce.statut != Annonce.VENDUE:
        raise ErreurVente("Cette annonce n'est pas marquée comme vendue.")
    vente = annonce.ventes.filter(annulee=False).first()
    if vente:
        vente.annulee = True
        vente.date_annulation = timezone.now()
        vente.save(update_fields=["annulee", "date_annulation"])
    annonce.statut = Annonce.PUBLIEE
    annonce.date_vente = None
    annonce.save(update_fields=["statut", "date_vente", "date_modification", "slug"])
    for conversation in annonce.conversations.filter(
        statut=Conversation.FERMEE, motif_fermeture=Conversation.MOTIF_VENDU
    ):
        conversation.ajouter_message_systeme(
            "Bonne nouvelle : l'objet est de nouveau disponible. Vous pouvez reprendre la discussion.",
            notifier=conversation.acheteur,
        )
    return vente


# ---------- avis ----------

def ventes_a_noter(utilisateur):
    """Ventes (récentes, non annulées) pour lesquelles `utilisateur` n'a pas encore noté."""
    limite = timezone.now() - timedelta(days=settings.FENETRE_AVIS_JOURS)
    return (
        Vente.objects.filter(annulee=False, date__gte=limite)
        .filter(Q(vendeur=utilisateur) | Q(acheteur=utilisateur))
        .exclude(avis__auteur=utilisateur)
        .select_related("annonce", "vendeur__profil", "acheteur__profil")
    )


def peut_noter(vente, utilisateur):
    if vente.annulee or utilisateur.pk not in (vente.vendeur_id, vente.acheteur_id):
        return False
    if vente.date < timezone.now() - timedelta(days=settings.FENETRE_AVIS_JOURS):
        return False
    return not vente.avis.filter(auteur=utilisateur).exists()


@transaction.atomic
def creer_avis(vente, auteur, etoiles, commentaire=""):
    if not peut_noter(vente, auteur):
        raise ErreurVente("Vous ne pouvez pas noter cette vente.")
    cible = vente.autre(auteur)
    maintenant = timezone.now()
    avis = Avis.objects.create(
        vente=vente, auteur=auteur, cible=cible, etoiles=etoiles, commentaire=commentaire.strip(),
        date_revelation=maintenant + timedelta(days=settings.DELAI_REVELATION_AVIS_JOURS),
    )
    # Dès que les deux ont noté (ou que l'autre avis est déjà public), tout devient visible.
    if Avis.objects.filter(vente=vente, auteur=cible).exists():
        Avis.objects.filter(vente=vente).update(visible=True)
        avis.visible = True
    return avis


def reveler_avis_echus():
    """Rend visibles les avis dont le délai de 7 jours est écoulé (commande planifiée)."""
    return Avis.objects.filter(visible=False, date_revelation__lte=timezone.now()).update(visible=True)


def avis_publics():
    return Avis.objects.filter(visible=True, masque=False, vente__annulee=False)


def stats_utilisateur(utilisateur):
    """(moyenne, nombre d'avis) comptant uniquement les avis publics."""
    agregat = avis_publics().filter(cible=utilisateur).aggregate(moyenne=Avg("etoiles"), nombre=Count("id"))
    return agregat["moyenne"], agregat["nombre"]
