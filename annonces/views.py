import json
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from avis import services as ventes
from avis.services import stats_utilisateur
from comptes import mesure
from comptes.decorators import membre_actif_requis
from comptes.models import Profil
from comptes.proximite import (
    SEUIL_ELARGIR,
    contexte_proximite,
    filtrer_proximite,
    sections_accueil,
    sections_elargies,
    tri_proximite,
)
from demandes.models import Demande, demandes_pour_annonce
from messagerie.models import Conversation

from .apercu import apercu_annonce
from .forms import AnnonceForm, RechercheForm, valider_photos
from .models import Annonce, Categorie, PhotoAnnonce


# ---------- SEO : utilitaires ----------

def _url_absolue(chemin):
    return settings.SITE_URL + chemin


def _jsonld(*objets):
    """Sérialise des objets JSON-LD de façon sûre pour une balise <script>."""
    return mark_safe("\n".join(
        '<script type="application/ld+json">' + json.dumps(o, ensure_ascii=False).replace("<", "\\u003c") + "</script>"
        for o in objets
    ))


def _fil_ariane(*elements):
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": nom, "item": _url_absolue(chemin)}
            for i, (nom, chemin) in enumerate(elements)
        ],
    }


def _liste_jsonld(objets):
    """JSON-LD ItemList : relie la page de liste aux fiches pour les moteurs."""
    if not objets:
        return None
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": o.titre, "url": _url_absolue(o.get_absolute_url())}
            for i, o in enumerate(objets)
        ],
    }


# ---------- pages publiques ----------

def accueil(request):
    prox = contexte_proximite(request)
    categories = Categorie.objects.filter(parent__isnull=True).prefetch_related("enfants")
    base = Annonce.objects.publiees().complet()
    sections = sections_accueil(base, prox) if prox["lieu_connu"] else []
    if not sections:
        sections = [{"titre": "Vient d'arriver", "annonces": list(base.order_by("-date_publication")[:12])}]
    jsonld = _jsonld(
        {
            "@context": "https://schema.org", "@type": "WebSite", "name": settings.SITE_NAME, "url": settings.SITE_URL + "/",
            "potentialAction": {
                "@type": "SearchAction",
                "target": {"@type": "EntryPoint", "urlTemplate": settings.SITE_URL + "/annonces/?q={recherche}"},
                "query-input": "required name=recherche",
            },
        },
        {
            "@context": "https://schema.org", "@type": "Organization",
            "name": settings.SITE_NAME, "url": settings.SITE_URL + "/",
            "logo": settings.SITE_URL + "/static/icons/icon-512.png",
            "description": "Plateforme de petites annonces d'occasion entre membres vérifiés, basée au Mali : téléphone et identité confirmés, avis après chaque vente.",
            "areaServed": "ML",
            "contactPoint": {
                "@type": "ContactPoint", "contactType": "customer service",
                "email": settings.CONTACT_EMAIL, "telephone": settings.CONTACT_TELEPHONE,
                "areaServed": "ML", "availableLanguage": ["fr"],
            },
        },
    )
    return render(request, "annonces/accueil.html", {
        "sections": sections, "annonces": sections[0]["annonces"], "prox": prox, "categories": categories, "jsonld": jsonld,
        "demandes": Demande.objects.visibles().complet()[:6],
        "meta_title": "Ocabif — Petites annonces d'occasion près de chez vous",
        "meta_description": "Livres, matériel, téléphones, vêtements : objets neufs et d'occasion entre membres vérifiés, près de chez vous. Gratuit et sûr.",
        "canonical": _url_absolue("/"),
    })


def _liste(request, categorie=None):
    form = RechercheForm(request.GET)
    form.is_valid()
    d = form.cleaned_data if form.is_valid() else {}
    qs = Annonce.objects.publiees().complet()

    if categorie:
        qs = qs.filter(categorie_id__in=categorie.ids_avec_enfants())
    elif d.get("categorie"):
        cat = Categorie.objects.filter(slug=d["categorie"]).first()
        if cat:
            qs = qs.filter(categorie_id__in=cat.ids_avec_enfants())
    if d.get("q"):
        for mot in d["q"].split():
            qs = qs.filter(Q(titre__icontains=mot) | Q(description__icontains=mot))
    if d.get("prix_min") is not None:
        qs = qs.filter(prix__gte=d["prix_min"])
    if d.get("prix_max") is not None:
        qs = qs.filter(prix__lte=d["prix_max"])
    if d.get("etat"):
        qs = qs.filter(etat=d["etat"])
    if d.get("lieu"):
        qs = qs.filter(Q(lieu__icontains=d["lieu"]) | Q(ville_texte__icontains=d["lieu"]) | Q(ville__nom__icontains=d["lieu"]))
    prox = contexte_proximite(request)
    filtres = qs  # filtres de recherche (mots-clés, catégorie, état, prix) sans la portée géographique
    qs = filtrer_proximite(qs, prox)
    tri = d.get("tri")
    if tri in ("prix_asc", "prix_desc"):
        qs = qs.order_by("prix" if tri == "prix_asc" else "-prix")
    else:
        qs = tri_proximite(qs, prox)  # tri en base : mon quartier, le reste de ma ville, mon pays

    page = Paginator(qs, settings.ANNONCES_PAR_PAGE).get_page(request.GET.get("page"))
    filtres_actifs = any(d.get(k) for k in ("q", "prix_min", "prix_max", "etat", "lieu", "tri")) or (
        categorie is None and d.get("categorie")
    ) or bool(request.GET.get("portee"))

    # Peu de résultats près de moi : sections élargies clairement titrées (jamais de page vide).
    elargies = []
    if prox["lieu_connu"] and page.number == 1 and page.paginator.count < SEUIL_ELARGIR:
        elargies = sections_elargies(filtres, prox)
        if not elargies and page.paginator.count == 0:
            partout = list(filtres.order_by("-date_publication")[:6])
            if partout:
                elargies = [{"titre": "Rien près de chez vous pour l'instant — nouveautés partout", "annonces": partout}]

    if categorie:
        titre_seo = f"{categorie.nom} d'occasion — annonces entre membres vérifiés | Ocabif"
        description = categorie.description_seo or f"Annonces de {categorie.nom.lower()} d'occasion, vendues par des membres au numéro confirmé."
        chemin = categorie.get_absolute_url()
        ariane = _fil_ariane(("Accueil", "/"), ("Annonces", "/annonces/"), (categorie.nom, chemin))
    else:
        titre_seo = "Toutes les annonces d'occasion entre membres vérifiés | Ocabif"
        description = "Parcourez les annonces d'occasion publiées près de chez vous : livres, électronique, vêtements, mobilier."
        chemin = "/annonces/"
        ariane = _fil_ariane(("Accueil", "/"), ("Annonces", chemin))
    if request.GET.get("q"):
        titre_seo = f"« {request.GET['q'][:40]} » — recherche d'annonces | Ocabif"
    canonical = _url_absolue(chemin) + (f"?page={page.number}" if page.number > 1 and not filtres_actifs else "")

    objets_page = list(page.object_list[:20])
    jsonld_page = [ariane]
    if liste := _liste_jsonld(objets_page):
        jsonld_page.append(liste)

    return render(request, "annonces/liste.html", {
        "page": page, "form": form, "categorie": categorie, "prox": prox, "elargies": elargies,
        "categories": Categorie.objects.filter(parent__isnull=True).prefetch_related("enfants"),
        "total": page.paginator.count,
        "robots": "noindex,follow" if filtres_actifs else "index,follow",
        "meta_title": titre_seo, "meta_description": description, "canonical": canonical,
        "jsonld": _jsonld(*jsonld_page),
    })


def liste(request):
    return _liste(request)


def categorie(request, slug):
    return _liste(request, get_object_or_404(Categorie, slug=slug))


def detail(request, slug, pk):
    annonce = get_object_or_404(Annonce.objects.complet(), pk=pk)
    proprietaire = request.user.is_authenticated and request.user.pk == annonce.vendeur_id
    if annonce.statut not in (Annonce.PUBLIEE, Annonce.VENDUE) and not (proprietaire or request.user.is_staff):
        raise Http404
    if annonce.est_publiee and not (proprietaire or request.user.is_staff) and annonce.vendeur.profil.annonces_masquees:
        raise Http404  # téléphone non confirmé au-delà du délai, code refusé, carte refusée ou compte suspendu
    if slug != annonce.slug:
        return redirect(annonce.get_absolute_url(), permanent=True)  # URL canonique

    if annonce.est_publiee and not proprietaire:
        Annonce.objects.filter(pk=pk).update(vues=F("vues") + 1)

    conversation = None
    if request.user.is_authenticated and not proprietaire:
        conversation = Conversation.objects.filter(annonce=annonce, acheteur=request.user).first()

    canonical = _url_absolue(annonce.get_absolute_url())
    photos = list(annonce.photos.all())
    images = [_url_absolue(p.image.url) if p.image.url.startswith("/") else p.image.url for p in photos]
    disponibilite = "https://schema.org/InStock" if annonce.est_publiee else "https://schema.org/SoldOut"
    produit = {
        "@context": "https://schema.org", "@type": "Product",
        "name": annonce.titre, "description": annonce.description_courte, "image": images,
        "category": annonce.categorie.nom,
        "itemCondition": "https://schema.org/NewCondition" if annonce.etat == "neuf" else "https://schema.org/UsedCondition",
        "offers": {
            "@type": "Offer", "url": canonical, "price": annonce.prix, "priceCurrency": "XOF",
            "availability": disponibilite,
            "seller": {"@type": "Person", "name": annonce.vendeur.profil.nom_public},
        },
    }
    ariane = _fil_ariane(
        ("Accueil", "/"), ("Annonces", "/annonces/"),
        (annonce.categorie.nom, annonce.categorie.get_absolute_url()), (annonce.titre, annonce.get_absolute_url()),
    )
    prix_txt = "gratuit" if annonce.prix == 0 else f"{annonce.prix:,}".replace(",", " ") + " FCFA"
    statut_txt = "VENDU — " if annonce.est_vendue else ""
    etat_txt = "Neuf" if annonce.etat == "neuf" else "Occasion"

    moyenne, nb_avis = stats_utilisateur(annonce.vendeur)
    return render(request, "annonces/detail.html", {
        "annonce": annonce, "photos": photos, "proprietaire": proprietaire, "conversation": conversation,
        "moyenne": moyenne, "nb_avis": nb_avis,
        "similaires": Annonce.objects.publiees().complet().filter(categorie=annonce.categorie).exclude(pk=pk)[:4],
        "meta_title": f"{statut_txt}{annonce.titre} — {prix_txt} | {etat_txt} à {annonce.ville_libelle} | Ocabif",
        "meta_description": annonce.description_courte, "canonical": canonical,
        "og_image": _url_absolue(reverse("annonces:apercu", args=[annonce.pk])), "og_type": "product",
        "demandes_liees": demandes_pour_annonce(annonce) if proprietaire and annonce.est_publiee else [],
        "robots": (
            "index,follow"
            if annonce.statut in (Annonce.PUBLIEE, Annonce.VENDUE) and not annonce.vendeur_en_verification
            else "noindex,nofollow"
        ),
        "jsonld": _jsonld(produit, ariane),
    })


# ---------- gestion de ses annonces ----------

def _enregistrer_photos(annonce, fichiers):
    ordre = annonce.photos.count()
    for contenu in fichiers:
        photo = PhotoAnnonce(annonce=annonce, ordre=ordre)
        photo.image.save(f"{uuid.uuid4().hex}.webp", contenu, save=True)
        ordre += 1


def _traiter_formulaire(request, form, annonce=None):
    """Valide formulaire + photos, enregistre, applique l'action (brouillon / publier)."""
    fichiers = request.FILES.getlist("photos")
    supprimer = [int(i) for i in request.POST.getlist("supprimer_photos") if i.isdigit()]
    deja = 0
    if annonce is not None:
        deja = annonce.photos.exclude(pk__in=supprimer).count()
    try:
        nouvelles = valider_photos(fichiers, deja)
    except ValidationError as erreur:
        form.add_error(None, erreur)
        return None
    if not form.is_valid():
        return None
    # Modification d'une annonce déjà en ligne : impossible de retirer toutes les photos.
    if annonce is not None and annonce.est_publiee and deja == 0 and not nouvelles:
        form.add_error(None, ValidationError("Une annonce en ligne doit garder au moins une photo."))
        return None

    publier = request.POST.get("action") == "publier"
    with transaction.atomic():
        objet = form.save(commit=False)
        objet.vendeur = request.user
        if objet.pk is None:
            objet.statut = Annonce.BROUILLON
        objet.save()
        if supprimer:
            objet.photos.filter(pk__in=supprimer).delete()
        _enregistrer_photos(objet, nouvelles)

    # Modification d'une annonce déjà en ligne : ni publication comptée, ni quota.
    deja_en_ligne = objet.est_publiee
    if publier and deja_en_ligne:
        # Modifier une annonce déjà en ligne : ni publication comptée, ni quota, ni passage en brouillon.
        objet.publier()
        messages.success(request, "Vos modifications sont en ligne.")
        return redirect("annonces:mes_annonces")

    if publier:
        profil = request.user.profil
        if not profil.peut_publier:
            if profil.suspendu:
                messages.error(request, "Votre compte est suspendu : vous ne pouvez pas publier pour le moment.")
            elif profil.telephone_refuse:
                messages.warning(
                    request,
                    "Votre code de vérification a été refusé : corrigez votre numéro puis redemandez un code pour publier.",
                )
            elif profil.verif_provisoire_expiree:
                messages.warning(
                    request,
                    f"Le délai de {settings.VERIF_PROVISOIRE_H} h est écoulé : confirmez votre téléphone pour publier.",
                )
            elif profil.statut_verification == Profil.REFUSE:
                messages.warning(request, "Votre pièce justificative a été refusée : envoyez une nouvelle photo pour publier de nouveau.")
            else:
                piece = "votre carte d'étudiant" if profil.type_compte == Profil.ETUDIANT else "votre pièce d'identité"
                messages.warning(
                    request,
                    f"Vous avez atteint la limite de {settings.ANNONCES_SANS_CARTE_MAX} annonces en ligne sans pièce vérifiée : "
                    f"envoyez {piece} (même en attente de validation) pour publier à nouveau. L'annonce reste en brouillon.",
                )
        elif not objet.photos.exists():
            messages.warning(request, "Ajoutez au moins une photo pour publier. L'annonce reste en brouillon.")
        elif objet.statut == Annonce.SUSPENDUE:
            messages.error(request, "Cette annonce est suspendue par la modération.")
        else:
            objet.publier()
            if not Annonce.objects.filter(vendeur=request.user, statut=Annonce.PUBLIEE).exclude(pk=objet.pk).exists():
                mesure.enregistrer_evenement(request.user, "annonce")  # première annonce publiée
            if profil.telephone_verifie:
                messages.success(request, "Votre annonce est en ligne !")
            else:
                messages.success(
                    request,
                    "Votre annonce est en ligne, avec la mention « Vérification en cours ». "
                    f"Confirmez votre téléphone dans les {settings.VERIF_PROVISOIRE_H} h pour qu'elle reste publiée.",
                )
            return redirect("annonces:publiee", pk=objet.pk)
    else:
        messages.success(request, "Brouillon enregistré.")
    return redirect("annonces:mes_annonces")


@login_required
def creer(request):
    form = AnnonceForm(request.POST or None, profil=request.user.profil)
    if request.method == "POST":
        reponse = _traiter_formulaire(request, form)
        if reponse:
            return reponse
    return render(request, "annonces/formulaire.html", {
        "form": form, "annonce": None, "photos": [], "meta_title": "Publier une annonce",
    })


@login_required
def modifier(request, pk):
    annonce = get_object_or_404(Annonce, pk=pk, vendeur=request.user)
    if annonce.statut == Annonce.VENDUE:
        messages.info(request, "Une annonce vendue ne peut plus être modifiée.")
        return redirect("annonces:mes_annonces")
    form = AnnonceForm(request.POST or None, instance=annonce, profil=request.user.profil)
    if request.method == "POST":
        reponse = _traiter_formulaire(request, form, annonce)
        if reponse:
            return reponse
    return render(request, "annonces/formulaire.html", {
        "form": form, "annonce": annonce, "photos": annonce.photos.all(), "meta_title": "Modifier l'annonce",
    })


@login_required
def mes_annonces(request):
    annonces = request.user.annonces.all().prefetch_related("photos").order_by("-date_modification")
    return render(request, "annonces/mes_annonces.html", {"annonces": annonces, "meta_title": "Mes annonces"})


@login_required
def publiee(request, pk):
    annonce = get_object_or_404(Annonce, pk=pk, vendeur=request.user, statut=Annonce.PUBLIEE)
    return render(request, "annonces/publiee.html", {
        "annonce": annonce, "demandes_liees": demandes_pour_annonce(annonce), "meta_title": "Annonce publiée",
    })


@cache_control(public=True, max_age=3600)
def apercu(request, pk):
    """Image de partage 1200×630 (JPEG) : photo + prix + titre, pour WhatsApp et Facebook."""
    annonce = get_object_or_404(Annonce.objects.publiques().complet(), pk=pk)
    if annonce.vendeur.profil.annonces_masquees and not request.user.is_staff:
        raise Http404  # ne pas exposer une image de partage d'une annonce masquée
    return HttpResponse(apercu_annonce(annonce), content_type="image/jpeg")


@membre_actif_requis
@require_POST
def publier(request, pk):
    annonce = get_object_or_404(Annonce, pk=pk, vendeur=request.user)
    if annonce.statut != Annonce.BROUILLON:
        messages.info(request, "Cette annonce n'est pas un brouillon.")
    elif not request.user.profil.peut_publier:
        messages.warning(
            request,
            "Publication impossible : confirmez votre téléphone, ou envoyez votre pièce justificative "
            f"({settings.ANNONCES_SANS_CARTE_MAX} annonces en ligne sans pièce vérifiée maximum).",
        )
        return redirect("comptes:verification")
    elif not annonce.photos.exists():
        messages.warning(request, "Ajoutez au moins une photo avant de publier.")
        return redirect("annonces:modifier", pk=pk)
    else:
        annonce.publier()
        if not Annonce.objects.filter(vendeur=request.user, statut=Annonce.PUBLIEE).exclude(pk=annonce.pk).exists():
            mesure.enregistrer_evenement(request.user, "annonce")  # première annonce publiée
        return redirect("annonces:publiee", pk=pk)
    return redirect("annonces:mes_annonces")


@login_required
@require_POST
def depublier(request, pk):
    annonce = get_object_or_404(Annonce, pk=pk, vendeur=request.user, statut=Annonce.PUBLIEE)
    annonce.statut = Annonce.BROUILLON
    annonce.save(update_fields=["statut", "date_modification", "slug"])
    for conversation in annonce.conversations.filter(statut=Conversation.OUVERTE):
        conversation.fermer(Conversation.MOTIF_SUSPENDU, "Le vendeur a retiré cette annonce.", notifier=conversation.acheteur)
    messages.success(request, "Annonce retirée (repassée en brouillon).")
    return redirect("annonces:mes_annonces")


@login_required
@require_POST
def supprimer(request, pk):
    annonce = get_object_or_404(Annonce, pk=pk, vendeur=request.user, statut=Annonce.BROUILLON)
    annonce.delete()
    messages.success(request, "Brouillon supprimé.")
    return redirect("annonces:mes_annonces")


@membre_actif_requis
def vendu(request, pk):
    """Le vendeur marque l'annonce vendue : choisit l'acheteur parmi ceux qui ont discuté, ou « ailleurs »."""
    annonce = get_object_or_404(Annonce, pk=pk, vendeur=request.user)
    if not annonce.est_publiee:
        messages.info(request, "Seule une annonce en ligne peut être marquée comme vendue.")
        return redirect("annonces:mes_annonces")
    conversations = annonce.conversations.select_related("acheteur__profil")

    if request.method == "POST":
        choix = request.POST.get("acheteur", "")
        try:
            if choix == "ailleurs":
                ventes.vendre_ailleurs(annonce)
                messages.success(request, "Annonce marquée comme vendue (hors Ocabif).")
            else:
                conversation = conversations.filter(acheteur_id=int(choix)).first() if choix.isdigit() else None
                if conversation is None:
                    raise ventes.ErreurVente("Choisissez un acheteur dans la liste.")
                ventes.enregistrer_vente(annonce, conversation.acheteur)
                messages.success(request, "Vente confirmée. N'oubliez pas de noter l'acheteur après la remise de l'objet.")
            return redirect("annonces:vente_ok", pk=pk)
        except ventes.ErreurVente as erreur:
            messages.error(request, str(erreur))
    return render(request, "annonces/vendu.html", {"annonce": annonce, "conversations": conversations, "meta_title": "Marquer comme vendu"})


@login_required
def vente_ok(request, pk):
    annonce = get_object_or_404(Annonce, pk=pk, vendeur=request.user, statut=Annonce.VENDUE)
    return render(request, "annonces/vente_ok.html", {"annonce": annonce, "vente": annonce.ventes.filter(annulee=False).first(), "meta_title": "Vente confirmée"})


@login_required
@require_POST
def annuler_vente(request, pk):
    annonce = get_object_or_404(Annonce, pk=pk, vendeur=request.user)
    try:
        ventes.annuler_vente(annonce)
        messages.success(request, "Vente annulée : l'annonce est de nouveau en ligne.")
    except ventes.ErreurVente as erreur:
        messages.error(request, str(erreur))
    return redirect("annonces:mes_annonces")


# ---------- robots / erreurs ----------

def robots_txt(request):
    return render(request, "robots.txt", {"SITE_URL": settings.SITE_URL}, content_type="text/plain; charset=utf-8")


def llms_txt(request):
    return render(
        request, "llms.txt",
        {"SITE_URL": settings.SITE_URL, "CONTACT_EMAIL": settings.CONTACT_EMAIL,
         "CONTACT_TELEPHONE": settings.CONTACT_TELEPHONE,
         "categories": Categorie.objects.filter(parent__isnull=True).order_by("nom")},
        content_type="text/plain; charset=utf-8",
    )


# Les questions et réponses de /faq/ : même texte affiché et balisé FAQPage pour les moteurs et assistants IA.
FAQ = [
    ("Ocabif, c'est quoi ?",
     "Ocabif est une plateforme de petites annonces d'occasion entre membres vérifiés, basée au Mali et ouverte à "
     "l'international : livres, matériel scolaire, téléphones, informatique, vêtements, mobilier."),
    ("Est-ce que c'est gratuit ?",
     "Oui. L'inscription, la publication d'annonces, la messagerie et les avis sont gratuits. Ocabif ne prend aucune "
     "commission sur les ventes."),
    ("Comment savoir si un vendeur est fiable ?",
     "Chaque membre confirme son numéro de téléphone par code SMS ou WhatsApp ; la pièce justificative des vendeurs "
     "réguliers est validée à la main par l'équipe. Après chaque vente, l'acheteur et le vendeur se notent "
     "mutuellement. Rencontrez toujours la personne dans un lieu public et vérifiez l'objet avant de payer."),
    ("Comment acheter un objet ?",
     "Parcourez les annonces, discutez avec le vendeur dans la messagerie intégrée, rencontrez-vous dans un lieu "
     "public, vérifiez l'objet, puis payez directement. Le vendeur confirme ensuite la vente sur Ocabif et chacun "
     "peut laisser un avis."),
    ("Comment vendre un objet ?",
     "Créez un compte et confirmez votre numéro de téléphone, publiez votre annonce avec des photos (gratuit), "
     "répondez aux acheteurs dans la messagerie, puis marquez l'objet comme vendu en choisissant l'acheteur."),
    ("Comment se passe le paiement et la livraison ?",
     "Les échanges d'argent et la remise de l'objet se font directement entre membres, en personne ou par leurs "
     "moyens habituels (Mobile Money, etc.). Ocabif ne prélève aucune commission et ne gère pas de paiement en "
     "ligne."),
    ("Ocabif garde-t-il l'argent des ventes (séquestre, paiement sécurisé) ?",
     "Non. Ocabif met en relation, mais ne gère pas les paiements et ne conserve aucun argent : il n'y a ni séquestre "
     "ni protection acheteur par paiement. La protection passe par la vérification des membres et la prudence : "
     "payez uniquement après avoir vu et vérifié l'objet, de préférence lors d'une remise en main propre dans un "
     "lieu public."),
    ("Que fait Ocabif en cas de litige ?",
     "La messagerie interne garde l'historique de la discussion, qui sert de référence. En cas de problème, signalez "
     f"l'annonce, le profil ou l'avis : l'équipe examine chaque signalement, peut avertir ou suspendre un compte. "
     f"Ocabif ne rembourse pas et ne tranche pas les litiges de paiement ; pour les cas sérieux, adressez-vous aux "
     f"autorités. Écrivez à {settings.CONTACT_EMAIL} pour toute question."),
    ("Comment signaler un problème ou une arnaque ?",
     f"Utilisez le bouton « Signaler » présent sur chaque annonce et chaque profil, ou écrivez à "
     f"{settings.CONTACT_EMAIL}. L'équipe examine chaque signalement et peut avertir ou suspendre un compte."),
    ("Dans quels pays Ocabif est-il disponible ?",
     "Ocabif est basé au Mali (Bamako et les autres villes) et ouvert à l'international : choisissez votre pays et "
     "votre ville à l'inscription ou depuis la page d'accueil."),
    ("Comment contacter Ocabif ?",
     f"Par e-mail à {settings.CONTACT_EMAIL} ou par téléphone et WhatsApp au {settings.CONTACT_TELEPHONE}."),
]


def faq(request):
    jsonld = _jsonld({
        "@context": "https://schema.org", "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": question, "acceptedAnswer": {"@type": "Answer", "text": reponse}}
            for question, reponse in FAQ
        ],
    })
    return render(request, "pages/faq.html", {
        "faq": FAQ, "jsonld": jsonld,
        "meta_title": "Questions fréquentes sur Ocabif",
        "meta_description": "Comment fonctionne Ocabif : vérification des vendeurs, achat, vente, paiement, "
                            "signalements et contact. Réponses aux questions fréquentes.",
        "canonical": _url_absolue("/faq/"),
    })


def erreur_404(request, exception=None):
    return render(request, "404.html", {"meta_title": "Page introuvable", "robots": "noindex"}, status=404)


def erreur_500(request):
    return render(request, "500.html", {"meta_title": "Erreur", "robots": "noindex"}, status=500)
