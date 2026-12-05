"""Agrégats quotidiens pour les barres d'activité de la page Gestion (réservé au staff)."""
from datetime import timedelta

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from annonces.models import Annonce
from avis.models import Vente
from comptes.models import Profil

JOURS = 30
HAUTEUR = 72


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


LARGEUR = 300


def _barres(valeurs, largeur=LARGEUR, hauteur=HAUTEUR):
    """Convertit une série en rectangles SVG prêts à afficher (lisibles en clair et en sombre)."""
    maximum = max(valeurs + [1])
    pas = largeur / len(valeurs)
    rects = []
    for i, v in enumerate(valeurs):
        h = max(round((v / maximum) * (hauteur - 4), 1), (2 if v else 0))
        rects.append({"x": round(i * pas, 1), "y": round(hauteur - h, 1), "h": h})
    return rects


def activite_30_jours():
    """Quatre séries quotidiennes sur 30 jours : annonces publiées, ventes, inscriptions, confirmations.

    Le staff est exclu des inscriptions et des confirmations (activité des membres uniquement).
    """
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
            "valeurs": _compte_par_jour(Profil.objects.filter(utilisateur__is_staff=False), "date_inscription", debut),
        },
        {
            "cle": "confirmations", "libelle": "Téléphones confirmés",
            "valeurs": _compte_par_jour(
                Profil.objects.filter(
                    utilisateur__is_staff=False, date_confirmation_telephone__isnull=False
                ),
                "date_confirmation_telephone", debut,
            ),
        },
    ]
    for serie in series:
        serie["total"] = sum(serie["valeurs"])
        serie["maximum"] = max(serie["valeurs"] + [0])
        serie["barres"] = _barres(serie["valeurs"])
        serie["vide"] = serie["total"] == 0
    return {
        "jours": JOURS, "debut": debut,
        "fin": timezone.localdate(), "series": series,
    }
