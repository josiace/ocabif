"""Filtre de proximité : ma ville par défaut (mon quartier d'abord), puis mon pays.

Le membre connecté est localisé par son profil ; le visiteur non connecté par un cookie
(`oclieu`). Sans lieu connu, tout est affiché (le contenu indexé ne dépend donc pas du
cookie) et un sélecteur propose de choisir. La portée par défaut est « Ma ville » ;
« Mon quartier » reste un filtre à choisir. Le tri se fait en base de données
(`Case`/`When` annoté `prox`, soutenu par les index statut+quartier / ville / pays).
"""
from django.db.models import Case, IntegerField, Value, When

from .models import Pays

COOKIE = "oclieu"
SEUIL_ELARGIR = 4
PORTEES = [
    ("quartier", "Mon quartier"),
    ("ville", "Ma ville"),
    ("pays", "Mon pays"),
    ("partout", "Partout"),
]


def lieu_de(request):
    """(pays, ville, quartier) du visiteur : profil si connecté, sinon cookie."""
    if request.user.is_authenticated:
        profil = request.user.profil
        return profil.pays, profil.ville, profil.quartier
    return _lieu_cookie(request)


def _lieu_cookie(request):
    parties = (request.COOKIES.get(COOKIE) or "").split("|")
    pays = Pays.objects.filter(code=parties[0]).first() if parties[0] else None
    if pays is None:
        return None, None, None
    ville = pays.villes.filter(pk=parties[1]).first() if len(parties) > 1 and parties[1].isdigit() else None
    quartier = ville.quartiers.filter(pk=parties[2]).first() if ville and len(parties) > 2 and parties[2].isdigit() else None
    return pays, ville, quartier


def _portee_par_defaut(lieu):
    """Par défaut « Ma ville » : tout le monde y retrouve ses annonces, quartier compris."""
    pays, ville, _quartier = lieu
    if ville:
        return "ville"
    if pays:
        return "pays"
    return "partout"


def portee_de(request, lieu):
    demandee = request.GET.get("portee")
    return demandee if demandee in dict(PORTEES) else _portee_par_defaut(lieu)


def contexte_proximite(request):
    """Portée et lieu retenus, plus les liens des filtres Mon quartier / Ma ville / Mon pays / Partout."""
    lieu = lieu_de(request)
    portee = portee_de(request, lieu)
    return {
        "pays": lieu[0], "ville": lieu[1], "quartier": lieu[2],
        "portee": portee, "lieu_connu": any(lieu),
        "urls_portees": _urls_portees(request, lieu, portee),
    }


def _urls_portees(request, lieu, portee_actuelle):
    par_defaut = _portee_par_defaut(lieu)
    urls = []
    for valeur, label in PORTEES:
        params = request.GET.copy()
        params.pop("page", None)
        if valeur == par_defaut:
            params.pop("portee", None)  # URL propre pour la portée par défaut
        else:
            params["portee"] = valeur
        requete = ("?" + params.urlencode()) if params else ""
        urls.append({"valeur": valeur, "label": label, "url": request.path + requete, "actif": valeur == portee_actuelle})
    return urls


def filtrer_proximite(qs, prox):
    """Restreint le queryset à la portée choisie (« Partout » ne filtre rien)."""
    if prox["portee"] == "quartier" and prox["quartier"]:
        return qs.filter(quartier=prox["quartier"])
    if prox["portee"] == "ville" and prox["ville"]:
        return qs.filter(ville=prox["ville"])
    if prox["portee"] == "pays" and prox["pays"]:
        return qs.filter(pays=prox["pays"])
    return qs


def tri_proximite(qs, prox, champ_date="-date_publication"):
    """Tri en base : mon quartier d'abord, puis le reste de ma ville, puis mon pays, puis le reste."""
    quartier, ville, pays = prox["quartier"], prox["ville"], prox["pays"]
    if prox["portee"] == "quartier" and quartier:
        return qs.order_by(champ_date)  # un seul quartier concerné : le tri par proximité n'apporte rien
    if prox["portee"] == "ville" and ville:
        if not quartier:
            return qs.order_by(champ_date)  # une seule ville concernée, sans quartier connu
        return qs.annotate(
            prox=Case(When(quartier=quartier, then=Value(0)), default=Value(1), output_field=IntegerField())
        ).order_by("prox", champ_date)  # mon quartier d'abord, puis le reste de ma ville
    if not (quartier or ville or pays):
        return qs.order_by(champ_date)
    whens = []
    if quartier:
        whens.append(When(quartier=quartier, then=Value(0)))
    if ville:
        whens.append(When(ville=ville, then=Value(1)))
    if pays:
        whens.append(When(pays=pays, then=Value(2)))
    return qs.annotate(prox=Case(*whens, default=Value(3), output_field=IntegerField())).order_by("prox", champ_date)


def sections_elargies(modele_objects, prox, champ_date="-date_publication"):
    """Quand il y a peu de résultats près de moi : sections élargies clairement titrées (jamais de page vide).

    `modele_objects` doit déjà porter les mêmes filtres que la liste (mots-clés, catégorie,
    état, prix) : l'élargissement ne joue que sur le rayon géographique, jamais sur la recherche.
    """
    sections = []
    if prox["portee"] == "quartier" and prox["ville"]:
        extra = modele_objects.filter(ville=prox["ville"])
        if prox["quartier"]:
            extra = extra.exclude(quartier=prox["quartier"])
        sections.append((f"Élargi — dans votre ville : {prox['ville'].nom}", extra))
    elif prox["portee"] == "ville" and prox["pays"]:
        extra = modele_objects.filter(pays=prox["pays"])
        if prox["ville"]:
            extra = extra.exclude(ville=prox["ville"])
        sections.append((f"Élargi — dans votre pays : {prox['pays'].nom}", extra))
    resultat = []
    for titre, extra in sections:
        annonces = list(extra.order_by(champ_date)[:6])
        if annonces:
            resultat.append({"titre": titre, "annonces": annonces})
    return resultat


def sections_accueil(qs, prox, limite=12):
    """Accueil : d'abord mon quartier, puis ma ville, puis mon pays (sections titrées)."""
    sections = []
    if prox["quartier"]:
        pres = list(qs.filter(quartier=prox["quartier"]).order_by("-date_publication")[:limite])
        if pres:
            sections.append({"titre": f"Près de vous — {prox['quartier'].nom}", "annonces": pres})
    if prox["ville"]:
        ville_qs = qs.filter(ville=prox["ville"])
        if prox["quartier"]:
            ville_qs = ville_qs.exclude(quartier=prox["quartier"])
        annonces_ville = list(ville_qs.order_by("-date_publication")[:limite])
        if annonces_ville:
            sections.append({"titre": f"Dans votre ville — {prox['ville'].nom}", "annonces": annonces_ville})
    if prox["pays"]:
        pays_qs = qs.filter(pays=prox["pays"])
        if prox["ville"]:
            pays_qs = pays_qs.exclude(ville=prox["ville"])
        annonces_pays = list(pays_qs.order_by("-date_publication")[:limite])
        if annonces_pays:
            sections.append({"titre": f"Dans votre pays — {prox['pays'].nom}", "annonces": annonces_pays})
    return sections


def valeur_cookie(pays, ville, quartier):
    return "|".join([
        pays.code if pays else "",
        str(ville.pk) if ville else "",
        str(quartier.pk) if quartier else "",
    ])
