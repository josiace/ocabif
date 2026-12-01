"""Alertes de modération. Le système propose, l'humain décide : rien n'est suspendu automatiquement."""
from collections import defaultdict

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Avg, Count, Q

from annonces.models import Annonce

from .models import Signalement

User = get_user_model()


def utilisateurs_a_surveiller():
    """Membres à examiner : moyenne basse après assez d'avis, ou signalés par plusieurs personnes."""
    public = Q(avis_recus__visible=True, avis_recus__masque=False, avis_recus__vente__annulee=False)
    notes = {
        u.pk: u
        for u in User.objects.filter(is_staff=False, profil__suspendu=False)
        .annotate(moyenne=Avg("avis_recus__etoiles", filter=public), nb_avis=Count("avis_recus", filter=public, distinct=True))
        .select_related("profil")
    }

    auteurs = defaultdict(set)
    for utilisateur_id, vendeur_id, demandeur_id, auteur_id in Signalement.objects.exclude(statut=Signalement.REJETE).values_list(
        "utilisateur_id", "annonce__vendeur_id", "demande__auteur_id", "auteur_id"
    ):
        cible = utilisateur_id or vendeur_id or demandeur_id
        if cible:
            auteurs[cible].add(auteur_id)

    alertes = []
    for pk, utilisateur in notes.items():
        raisons = []
        moyenne, nb_avis = utilisateur.moyenne, utilisateur.nb_avis
        if nb_avis >= settings.SEUIL_ALERTE_NB_AVIS and moyenne is not None and moyenne < settings.SEUIL_ALERTE_MOYENNE:
            raisons.append(f"moyenne {moyenne:.1f}/5 sur {nb_avis} avis")
        nb_signalements = len(auteurs.get(pk, ()))
        if nb_signalements >= settings.SEUIL_ALERTE_SIGNALEMENTS:
            raisons.append(f"{nb_signalements} signalements distincts")
        if raisons:
            alertes.append(
                {"utilisateur": utilisateur, "raisons": raisons, "moyenne": moyenne, "nb_avis": nb_avis, "nb_signalements": nb_signalements}
            )
    return alertes


def suspendre_compte(utilisateur, motif):
    from django.utils import timezone

    profil = utilisateur.profil
    profil.suspendu = True
    profil.motif_suspension = motif[:200]
    profil.date_suspension = timezone.now()
    profil.save(update_fields=["suspendu", "motif_suspension", "date_suspension"])
    Annonce.objects.filter(vendeur=utilisateur, statut=Annonce.PUBLIEE).update(
        statut=Annonce.SUSPENDUE, motif_suspension="compte"
    )
    from demandes.models import Demande

    Demande.objects.filter(auteur=utilisateur, statut=Demande.ACTIVE).update(statut=Demande.SUSPENDUE, motif_suspension="compte")


def lever_suspension(utilisateur):
    profil = utilisateur.profil
    profil.suspendu = False
    profil.motif_suspension = ""
    profil.date_suspension = None
    profil.save(update_fields=["suspendu", "motif_suspension", "date_suspension"])
    Annonce.objects.filter(vendeur=utilisateur, statut=Annonce.SUSPENDUE, motif_suspension="compte").update(
        statut=Annonce.PUBLIEE, motif_suspension=""
    )
    from demandes.models import Demande

    Demande.objects.filter(auteur=utilisateur, statut=Demande.SUSPENDUE, motif_suspension="compte").update(
        statut=Demande.ACTIVE, motif_suspension=""
    )
