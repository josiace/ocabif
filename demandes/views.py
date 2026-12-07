
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from annonces.apercu import apercu_texte
from annonces.models import Annonce, Categorie
from annonces.views import _fil_ariane, _jsonld, _liste_jsonld, _url_absolue
from comptes.decorators import membre_actif_requis, telephone_requis
from comptes.proximite import (
    SEUIL_ELARGIR,
    contexte_proximite,
    filtrer_proximite,
    sections_elargies,
    tri_proximite,
)
from messagerie.models import Conversation
from messagerie.views import _envoyer, _trop_de_messages
from avis.services import stats_utilisateur

from .forms import DemandeForm, RechercheDemandeForm
from .models import Demande, Proposition


def _est_proprietaire(request, demande):
    return request.user.is_authenticated and request.user.pk == demande.auteur_id


# ---------- pages publiques ----------

def liste(request):
    form = RechercheDemandeForm(request.GET)
    d = form.cleaned_data if form.is_valid() else {}
    qs = Demande.objects.visibles().complet()
    categorie = None
    if d.get("categorie"):
        categorie = Categorie.objects.filter(slug=d["categorie"]).first()
        if categorie:
            qs = qs.filter(categorie_id__in=categorie.ids_avec_enfants())
    for mot in (d.get("q") or "").split():
        qs = qs.filter(Q(titre__icontains=mot) | Q(description__icontains=mot))
    prox = contexte_proximite(request)
    filtres = qs  # filtres de recherche (mots-clés, catégorie) sans la portée géographique
    qs = filtrer_proximite(qs, prox)
    qs = tri_proximite(qs, prox, champ_date="-date_creation")  # tri en base : mon quartier, le reste de ma ville
    page = Paginator(qs, settings.ANNONCES_PAR_PAGE).get_page(request.GET.get("page"))
    filtres_actifs = bool(d.get("q") or categorie or request.GET.get("portee"))
    elargies = []
    if prox["lieu_connu"] and page.number == 1 and page.paginator.count < SEUIL_ELARGIR:
        elargies = sections_elargies(filtres, prox, champ_date="-date_creation")
        if not elargies and page.paginator.count == 0:
            partout = list(filtres.order_by("-date_creation")[:6])
            if partout:
                elargies = [{"titre": "Aucune recherche près de chez vous — ailleurs", "annonces": partout}]
    chemin = "/je-cherche/"
    objets_page = list(page.object_list[:20])
    jsonld_page = [_fil_ariane(("Accueil", "/"), ("Je cherche", chemin))]
    if liste := _liste_jsonld(objets_page):
        jsonld_page.append(liste)
    return render(request, "demandes/liste.html", {
        "page": page, "total": page.paginator.count, "categorie": categorie, "filtres_actifs": filtres_actifs,
        "prox": prox, "elargies": elargies,
        "categories": Categorie.objects.filter(parent__isnull=True),
        "robots": "noindex,follow" if filtres_actifs else "index,follow",
        "meta_title": "Je cherche : demandes d'objets près de chez vous | Ocabif",
        "meta_description": "Livres, matériel, téléphones… les membres publient ce qu'ils cherchent près de chez eux. Vous l'avez ? Proposez votre objet en deux clics.",
        "canonical": _url_absolue(chemin) + (f"?page={page.number}" if page.number > 1 and not filtres_actifs else ""),
        "jsonld": _jsonld(*jsonld_page),
    })


def detail(request, slug, pk):
    demande = get_object_or_404(Demande.objects.complet(), pk=pk)
    proprietaire = _est_proprietaire(request, demande)
    if demande.statut == Demande.SUSPENDUE and not (proprietaire or request.user.is_staff):
        raise Http404
    if demande.auteur.profil.annonces_masquees and not (proprietaire or request.user.is_staff):
        raise Http404  # délai dépassé, code refusé, carte refusée ou compte suspendu
    if slug != demande.slug:
        return redirect(demande.get_absolute_url(), permanent=True)
    if demande.est_active and not proprietaire:
        Demande.objects.filter(pk=pk).update(vues=F("vues") + 1)

    annonces_possibles, deja_proposees = [], set()
    peut_proposer = (
        request.user.is_authenticated and not proprietaire and demande.est_active and request.user.profil.peut_demarrer
    )
    if peut_proposer:
        deja_proposees = set(demande.propositions.filter(annonce__vendeur=request.user).values_list("annonce_id", flat=True))
        annonces_possibles = list(Annonce.objects.publiees().filter(vendeur=request.user).exclude(pk__in=deja_proposees))

    moyenne, nb_avis = stats_utilisateur(demande.auteur)
    canonical = _url_absolue(demande.get_absolute_url())
    budget = f" — budget {demande.budget_txt}" if demande.budget_max else ""
    return render(request, "demandes/detail.html", {
        "demande": demande, "proprietaire": proprietaire, "peut_proposer": peut_proposer,
        "annonces_possibles": annonces_possibles, "deja_proposees": len(deja_proposees),
        "moyenne": moyenne, "nb_avis": nb_avis,
        "nb_propositions": demande.propositions.count() if proprietaire else 0,
        "meta_title": f"Je cherche : {demande.titre}{budget} | {demande.ville_libelle} | Ocabif",
        "meta_description": demande.description_courte, "canonical": canonical,
        "og_image": _url_absolue(f"/je-cherche/{demande.pk}/apercu.jpg"),
        "robots": (
            "index,follow" if demande.est_active and not demande.auteur_en_verification else "noindex,follow"
        ),
        "jsonld": _jsonld(_fil_ariane(("Accueil", "/"), ("Je cherche", "/je-cherche/"), (demande.titre, demande.get_absolute_url()))),
    })


@cache_control(public=True, max_age=3600)
def apercu(request, pk):
    """Image de partage 1200×630 (WhatsApp, Facebook) : « Je cherche … » + budget."""
    demande = get_object_or_404(Demande.objects.complet(), pk=pk)
    if demande.statut == Demande.SUSPENDUE or (demande.auteur.profil.annonces_masquees and not request.user.is_staff):
        raise Http404
    image = apercu_texte("JE CHERCHE", demande.titre, demande.budget_txt and f"Budget : {demande.budget_txt}", f"{demande.ville_libelle} · Ocabif")
    return HttpResponse(image, content_type="image/jpeg")


# ---------- gestion de ses recherches ----------

@login_required
def mes_demandes(request):
    demandes = request.user.demandes.select_related("categorie").prefetch_related("propositions")
    return render(request, "demandes/mes_demandes.html", {"demandes": demandes, "meta_title": "Mes recherches"})


@membre_actif_requis
def creer(request):
    actives = request.user.demandes.actives().count()
    if actives >= settings.DEMANDES_ACTIVES_MAX:
        messages.warning(request, f"Vous avez déjà {actives} recherches en cours. Marquez-en une comme trouvée ou supprimez-en une.")
        return redirect("demandes:mes_demandes")
    initial = {"titre": request.GET.get("titre", "")[:120]}
    form = DemandeForm(request.POST or None, initial=initial, profil=request.user.profil)
    if request.method == "POST" and form.is_valid():
        demande = form.save(commit=False)
        demande.auteur = request.user
        demande.save()
        return redirect("demandes:publiee", pk=demande.pk)
    return render(request, "demandes/formulaire.html", {"form": form, "meta_title": "Publier une recherche"})


@membre_actif_requis
def modifier(request, pk):
    demande = get_object_or_404(Demande, pk=pk, auteur=request.user)
    if demande.statut == Demande.SUSPENDUE:
        messages.error(request, "Cette recherche est suspendue par la modération.")
        return redirect("demandes:mes_demandes")
    form = DemandeForm(request.POST or None, instance=demande, profil=request.user.profil)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Recherche mise à jour.")
        return redirect(demande.get_absolute_url())
    return render(request, "demandes/formulaire.html", {"form": form, "demande": demande, "meta_title": "Modifier ma recherche"})


@login_required
def publiee(request, pk):
    demande = get_object_or_404(Demande, pk=pk, auteur=request.user)
    return render(request, "demandes/publiee.html", {"demande": demande, "meta_title": "Recherche publiée"})


@login_required
@require_POST
def trouvee(request, pk):
    demande = get_object_or_404(Demande, pk=pk, auteur=request.user)
    if demande.statut == Demande.ACTIVE:
        demande.marquer_trouvee()
        messages.success(request, "Super, recherche marquée comme trouvée. Pensez à noter le vendeur après l'achat.")
    return redirect("demandes:mes_demandes")


@membre_actif_requis
@require_POST
def relancer(request, pk):
    demande = get_object_or_404(Demande, pk=pk, auteur=request.user)
    if demande.statut == Demande.SUSPENDUE:
        messages.error(request, "Cette recherche est suspendue par la modération.")
    elif request.user.demandes.actives().exclude(pk=pk).count() >= settings.DEMANDES_ACTIVES_MAX:
        messages.warning(request, "Trop de recherches en cours : terminez-en une d'abord.")
    else:
        demande.relancer()
        messages.success(request, f"Recherche remise en ligne pour {settings.DEMANDE_DUREE_JOURS} jours.")
    return redirect("demandes:mes_demandes")


@login_required
@require_POST
def supprimer(request, pk):
    demande = get_object_or_404(Demande, pk=pk, auteur=request.user)
    demande.delete()
    messages.success(request, "Recherche supprimée.")
    return redirect("demandes:mes_demandes")


# ---------- répondre à une recherche ----------

@telephone_requis
@require_POST
def proposer(request, pk):
    """Un vendeur propose une de ses annonces : ouvre (ou réutilise) la discussion avec l'auteur de la recherche."""
    demande = get_object_or_404(Demande.objects.select_related("auteur__profil"), pk=pk)
    retour = demande.get_absolute_url()
    if demande.auteur_id == request.user.pk:
        messages.info(request, "C'est votre propre recherche.")
        return redirect(retour)
    if not demande.est_active or demande.auteur.profil.annonces_masquees:
        # Recherche expirée, suspendue, ou auteur masqué (délai dépassé, code refusé, carte refusée, suspension).
        messages.info(request, "Cette recherche n'est plus d'actualité.")
        return redirect(retour)
    annonce_id = request.POST.get("annonce", "")
    annonce = Annonce.objects.publiees().filter(pk=annonce_id, vendeur=request.user).first() if annonce_id.isdigit() else None
    if annonce is None:
        messages.warning(request, "Choisissez une de vos annonces en ligne à proposer.")
        return redirect(retour)
    texte = (request.POST.get("texte") or "").strip()[:1500]
    if _trop_de_messages(request.user):
        messages.warning(request, "Doucement : trop de messages en peu de temps.")
        return redirect(retour)
    proposition, creee = Proposition.objects.get_or_create(demande=demande, annonce=annonce)
    conversation, _ = Conversation.objects.get_or_create(annonce=annonce, acheteur=demande.auteur)
    if not creee:
        messages.info(request, "Vous avez déjà proposé cette annonce.")
        return redirect(conversation)
    if not conversation.est_ouverte:
        messages.info(request, "Cette discussion est fermée.")
        return redirect(retour)
    entete = f"Bonjour, j'ai peut-être ce que vous cherchez (votre recherche : « {demande.titre} »)."
    _envoyer(conversation, request.user, f"{entete}\n\n{texte}" if texte else entete)
    messages.success(request, "Proposition envoyée. Vous pouvez continuer la discussion ici.")
    return redirect(conversation)
