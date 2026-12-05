"""Agrégats quotidiens pour les courbes de la page Gestion (réservé au staff)."""
from datetime import timedelta

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from annonces.models import Annonce
from avis.models import Vente
from comptes.models import DemandeVerification, Profil

JOURS = 30


def _compte_par_jour(queryset, champ_date, debut):
    """Compte les objets par jour (fuseau local) depuis la date de début ; renvoie JOURS entiers."""
    comptes = (
        queryset.filter(**{f"{champ_date}__date__gte": debut})
        .annotate(jour=TruncDate(champ_date))
        .values("jour")
        .annotate(total=Count("pk"))
    )
    donnees = {c["jour"]: c["total"] for c in comptes}
    return [donnees.get(debut + timedelta(days=i), 0) for i in range(JOURS)]


def _points(valeurs, largeur=300, hauteur=80):
    """Convertit une série en attribut « points » d'une polyline SVG."""
    maximum = max(valeurs + [1])
    pas = largeur / (len(valeurs) - 1)
    return " ".join(
        f"{i * pas:.1f},{hauteur - (v / maximum) * (hauteur - 4) - 2:.1f}"
        for i, v in enumerate(valeurs)
    )


def courbes_30_jours():
    """Quatre séries quotidiennes sur 30 jours : annonces publiées, ventes, inscriptions, confirmations."""
    debut = (timezone.now() - timedelta(days=JOURS - 1)).date()
    series = [
        {
            "cle": "annonces", "libelle": "Annonces publiées",
            "valeurs": _compte_par_jour(Annonce.objects.filter(date_publication__isnull=False), "date_publication", debut),
        },
        {
            "cle": "ventes", "libelle": "Ventes confirmées",
            "valeurs": _compte_par_jour(Vente.objects.filter(annulee=False), "date", debut),
        },
        {
            "cle": "inscriptions", "libelle": "Inscriptions",
            "valeurs": _compte_par_jour(Profil.objects.all(), "date_inscription", debut),
        },
        {
            "cle": "confirmations", "libelle": "Téléphones confirmés",
            "valeurs": _compte_par_jour(
                DemandeVerification.objects.filter(statut=DemandeVerification.CONFIRMEE), "traite_le", debut
            ),
        },
    ]
    for serie in series:
        serie["total"] = sum(serie["valeurs"])
        serie["points"] = _points(serie["valeurs"])
    return {"jours": JOURS, "debut": debut, "series": series}
