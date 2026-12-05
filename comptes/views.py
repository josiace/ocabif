import re
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.mail import send_mail
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from urllib.parse import quote
from django.views.decorators.http import require_POST

from annonces.models import Annonce
from avis.models import Avis, Vente
from avis.services import avis_publics, stats_utilisateur, ventes_a_noter
from demandes.models import Demande

from . import moderation
from .statistiques import activite_30_jours
from .forms import CarteForm, CodeForm, ConnexionForm, InscriptionForm, LieuVisiteurForm, RefusForm, SignalementForm, SuspensionForm, TelephoneForm
from . import proximite
from .models import CanalVerification, CodeVerification, DemandeVerification, EvenementGrowth, Filiere, Profil, Quartier, Signalement, Ville, VisiteJour
from . import mesure

User = get_user_model()
staff_requis = staff_member_required(login_url=reverse_lazy("comptes:connexion"))


class Connexion(LoginView):
    authentication_form = ConnexionForm
    template_name = "comptes/connexion.html"
    redirect_authenticated_user = True


def choisir_lieu(request):
    """Visiteur non connecté : choix pays/ville/quartier mémorisé dans un cookie (oclieu).

    Sans choix, les pages publiques affichent tout et proposent ce sélecteur.
    """
    if request.user.is_authenticated:
        return redirect("annonces:accueil")
    pays, ville, quartier = proximite._lieu_cookie(request)
    actuel = (pays.code if pays else "", ville.pk if ville else None, quartier.pk if quartier else None)
    form = LieuVisiteurForm(request.POST or None, actuel=actuel)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        reponse = redirect(_retour_sure(request))
        reponse.set_cookie(
            proximite.COOKIE, proximite.valeur_cookie(d.get("pays_obj"), d.get("ville_obj"), d.get("quartier_obj")),
            max_age=31536000, samesite="Lax",
        )
        messages.success(request, "Votre localisation est mémorisée : les annonces près de chez vous s'affichent en premier.")
        return reponse
    return render(request, "comptes/choisir_lieu.html", {
        "form": form, "next": request.GET.get("next", ""), "meta_title": "Choisir ma localisation",
    })


def _retour_sure(request):
    """URL de retour limitée aux chemins internes (pas d'ouverture vers l'extérieur)."""
    cible = request.POST.get("next") or request.GET.get("next") or "/"
    return cible if cible.startswith("/") and not cible.startswith("//") else "/"


def inscription(request):
    if request.user.is_authenticated:
        return redirect("comptes:mon_compte")
    form = InscriptionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        utilisateur = form.save()
        mesure.rattacher_a_l_inscription(utilisateur, request)
        # Une demande de confirmation est créée dès l'inscription : le membre envoie
        # lui-même le message prérempli depuis WhatsApp, l'équipe confirme à réception.
        DemandeVerification.emettre(utilisateur)
        login(request, utilisateur, backend="comptes.backends.ConnexionLimitee")
        messages.success(request, "Bienvenue sur Ocabif ! Sur la page suivante, envoyez le message de confirmation depuis votre WhatsApp.")
        return redirect("comptes:verification")
    return render(request, "comptes/inscription.html", {"form": form, "meta_title": "Créer un compte"})


@login_required
def verification(request):
    """Confirmation du téléphone : le membre envoie lui-même un message prérempli depuis WhatsApp ;
    en secours (numéro de l'expéditeur invisible), l'équipe lui transmet un code à 6 chiffres."""
    profil = request.user.profil
    code_form, carte_form = CodeForm(), CarteForm(etudiant=profil.type_compte == Profil.ETUDIANT)
    telephone_form = TelephoneForm(utilisateur=request.user, initial={"telephone": profil.telephone} if profil.telephone else None)

    if request.method == "POST":
        etape = request.POST.get("etape")
        if etape == "demander_message" and not profil.telephone_verifie:
            if DemandeVerification.emettre(request.user) is None:
                messages.warning(request, "Trop de demandes aujourd'hui. Réessayez demain ou contactez-nous.")
            return redirect("comptes:verification")

        if etape == "telephone" and not profil.telephone_verifie:
            telephone_form = TelephoneForm(request.POST, utilisateur=request.user)
            if telephone_form.is_valid():
                nouveau = telephone_form.cleaned_data["telephone"]
                if nouveau != profil.telephone:
                    profil.telephone = nouveau
                    # Invalide les codes et demandes en attente (ils sont conservés pour l'anti-abus).
                    CodeVerification.objects.filter(utilisateur=request.user, utilise=False).update(utilise=True, code_chiffre="")
                    DemandeVerification.objects.filter(
                        utilisateur=request.user, statut=DemandeVerification.EN_ATTENTE
                    ).update(statut=DemandeVerification.REFUSEE, traite_le=timezone.now())
                    profil.save(update_fields=["telephone"])
                    # Un éventuel refus n'est levé que par une confirmation de l'équipe.
                    messages.success(request, "Numéro corrigé. Vos demandes et codes en attente ont été invalidés : générez une nouvelle demande.")
                    return redirect("comptes:verification")
                messages.info(request, "Votre numéro est inchangé.")
                return redirect("comptes:verification")
            # Numéro invalide : on réaffiche la page avec les erreurs du formulaire.
            messages.error(request, "Corrigez votre numéro ci-dessous.")

        if etape == "verifier_code" and not profil.telephone_verifie:
            code_form = CodeForm(request.POST)
            if code_form.is_valid():
                if CodeVerification.verifier(request.user, code_form.cleaned_data["code"]):
                    profil.telephone_verifie = True
                    profil.telephone_refuse = False
                    profil.motif_refus_telephone = ""
                    if profil.date_confirmation_telephone is None:
                        profil.date_confirmation_telephone = timezone.now()
                    profil.save(update_fields=["telephone_verifie", "telephone_refuse", "motif_refus_telephone", "date_confirmation_telephone"])
                    # Confirmation par code de secours : on clôture demandes et codes en attente
                    # pour qu'aucun traitement d'équipe n'agisse ensuite sur un profil confirmé.
                    CodeVerification.objects.filter(utilisateur=request.user, utilise=False).update(utilise=True, code_chiffre="")
                    DemandeVerification.objects.filter(
                        utilisateur=request.user, statut=DemandeVerification.EN_ATTENTE
                    ).update(statut=DemandeVerification.REFUSEE, traite_le=timezone.now())
                    mesure.enregistrer_evenement(request.user, "signup")
                    messages.success(request, "Téléphone vérifié ✔")
                    return redirect("comptes:verification")
                messages.error(request, "Code incorrect ou expiré. Demandez un nouveau code à l'équipe.")

        if etape == "carte" and profil.statut_verification != Profil.VERIFIE:
            carte_form = CarteForm(request.POST, request.FILES, etudiant=profil.type_compte == Profil.ETUDIANT)
            if carte_form.is_valid():
                profil.supprimer_carte()
                profil.carte.save("carte.jpg", carte_form.cleaned_data["carte"], save=False)
                profil.statut_verification = Profil.EN_ATTENTE
                profil.motif_refus = ""
                profil.date_soumission = timezone.now()
                profil.save()
                messages.success(request, "Carte envoyée. Validation sous 24 h en général.")
                return redirect("comptes:verification")

    demande_verif = None if profil.telephone_verifie else DemandeVerification.en_cours(request.user)
    # Code de secours transmis par l'équipe (numéro de l'expéditeur invisible) : le champ de saisie n'apparaît que dans ce cas.
    code_en_cours = None if profil.telephone_verifie else CodeVerification.objects.filter(
        utilisateur=request.user, utilise=False, expire_le__gt=timezone.now()
    ).order_by("-cree_le").first()
    canaux_whatsapp, canaux_sms = [], []
    if demande_verif:
        for c in CanalVerification.objects.filter(actif=True):
            entree = {"libelle": c.libelle, "numero": c.numero_affiche, "lien": c.lien(demande_verif.message)}
            (canaux_whatsapp if c.type == CanalVerification.WHATSAPP else canaux_sms).append(entree)
    return render(request, "comptes/verification.html", {
        "profil": profil, "code_form": code_form, "carte_form": carte_form, "telephone_form": telephone_form,
        "piece_libelle": "carte d'étudiant" if profil.type_compte == Profil.ETUDIANT else "pièce d'identité",
        "max_sans_carte": settings.ANNONCES_SANS_CARTE_MAX,
        "code_en_cours": code_en_cours, "demande_verif": demande_verif,
        "canaux_whatsapp": canaux_whatsapp, "canaux_sms": canaux_sms,
        "message_disponible": CanalVerification.objects.filter(actif=True).exists(),
        "verif_provisoire_h": settings.VERIF_PROVISOIRE_H,
        "verif_message_h": settings.VERIF_MESSAGE_VALIDITE_H,
        "meta_title": "Vérifier mon compte",
    })


@login_required
def mon_compte(request):
    utilisateur = request.user
    moyenne, nb_avis = stats_utilisateur(utilisateur)
    return render(request, "comptes/mon_compte.html", {
        "profil": utilisateur.profil,
        "moyenne": moyenne, "nb_avis": nb_avis,
        "a_noter": ventes_a_noter(utilisateur),
        "nb_annonces": utilisateur.annonces.count(),
        "avis_recus": avis_publics().filter(cible=utilisateur).select_related("auteur__profil", "vente__annonce")[:10],
        "meta_title": "Mon compte",
    })


def profil_public(request, pk):
    membre = get_object_or_404(User.objects.select_related("profil"), pk=pk, is_active=True)
    moyenne, nb_avis = stats_utilisateur(membre)
    return render(request, "comptes/profil_public.html", {
        "membre": membre, "profil": membre.profil,
        "moyenne": moyenne, "nb_avis": nb_avis,
        "nb_ventes": Vente.objects.filter(vendeur=membre, annulee=False).count(),
        "annonces": Annonce.objects.publiees().filter(vendeur=membre).complet()[:12],
        "avis": avis_publics().filter(cible=membre).select_related("auteur__profil", "vente__annonce")[:20],
        "meta_title": f"Profil de {membre.profil.nom_public}",
    })


# ---------- signalements ----------

@login_required
def signaler(request, type_cible, pk):
    if type_cible == "annonce":
        cible = get_object_or_404(Annonce.objects.publiques(), pk=pk)
        proprietaire = cible.vendeur
        filtre = {"annonce": cible}
    elif type_cible == "membre":
        cible = get_object_or_404(User, pk=pk)
        proprietaire = cible
        filtre = {"utilisateur": cible}
    elif type_cible == "recherche":
        cible = get_object_or_404(Demande.objects.exclude(statut=Demande.SUSPENDUE), pk=pk)
        proprietaire = cible.auteur
        filtre = {"demande": cible}
    elif type_cible == "avis":
        cible = get_object_or_404(avis_publics(), pk=pk)
        proprietaire = cible.auteur
        filtre = {"avis": cible}
    else:
        raise Http404
    if proprietaire.pk == request.user.pk:
        messages.info(request, "Vous ne pouvez pas signaler votre propre contenu.")
        return redirect("annonces:accueil")
    if Signalement.objects.filter(auteur=request.user, **filtre).exists():
        messages.info(request, "Vous avez déjà signalé ce contenu. Merci, nous l'examinons.")
        return redirect("annonces:accueil")

    form = SignalementForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        signalement = form.save(commit=False)
        signalement.auteur = request.user
        for champ, valeur in filtre.items():
            setattr(signalement, champ, valeur)
        signalement.save()
        messages.success(request, "Merci, votre signalement a été transmis à l'équipe.")
        return redirect("annonces:accueil")
    return render(request, "comptes/signaler.html", {
        "form": form, "cible": cible, "type_cible": type_cible, "meta_title": "Signaler",
    })


# ---------- gestion (équipe) ----------

@staff_requis
def gestion(request):
    debut30 = timezone.now() - timedelta(days=30)
    visites = list(
        VisiteJour.objects.filter(jour__gte=debut30.date())
        .values("source").annotate(total=Sum("total")).order_by("-total")[:10]
    )
    inscriptions_source = list(
        Profil.objects.filter(date_inscription__gte=debut30)
        .values("source_inscription").annotate(total=Count("pk")).order_by("-total")[:10]
    )
    evenements = EvenementGrowth.objects.filter(
        statut__in=[EvenementGrowth.EN_ATTENTE, EvenementGrowth.ECHEC]
    ).order_by("prochaine_tentative")
    return render(request, "comptes/gestion/accueil.html", {
        "visites": visites, "total_visites": sum(x["total"] for x in visites),
        "inscriptions_source": inscriptions_source,
        "evenements": evenements, "growth_configure": mesure.config_ok(),
        "nb_validations": Profil.objects.filter(statut_verification=Profil.EN_ATTENTE).count(),
        "nb_telephones": DemandeVerification.objects.filter(
            statut=DemandeVerification.EN_ATTENTE, expire_le__gt=timezone.now(),
            utilisateur__profil__telephone_verifie=False,
        ).count(),
        "nb_signalements": Signalement.objects.filter(statut=Signalement.NOUVEAU).count(),
        "nb_alertes": len(moderation.utilisateurs_a_surveiller()),
        "nb_listes": Ville.objects.filter(validee=False).count() + Quartier.objects.filter(validee=False).count() + Filiere.objects.filter(validee=False).count(),
        "nb_membres": User.objects.count(),
        "nb_annonces": Annonce.objects.publiees().count(),
        "nb_ventes": Vente.objects.filter(annulee=False).count(),
        "courbes": activite_30_jours(),
        "meta_title": "Gestion",
    })


@staff_requis
def gestion_validations(request):
    profils = Profil.objects.filter(statut_verification=Profil.EN_ATTENTE).select_related("utilisateur").order_by("date_soumission")
    return render(request, "comptes/gestion/validations.html", {"profils": profils, "form": RefusForm(), "meta_title": "Validations"})


@staff_requis
def gestion_listes(request):
    """Villes, quartiers et filières ajoutés via « Autre » : à valider avant d'être visibles de tous."""
    villes = Ville.objects.filter(validee=False).select_related("pays").order_by("pays__nom", "nom")
    quartiers = Quartier.objects.filter(validee=False).select_related("ville__pays").order_by("ville__nom", "nom")
    filieres = Filiere.objects.filter(validee=False).order_by("nom")
    return render(request, "comptes/gestion/listes.html", {
        "villes": villes, "quartiers": quartiers, "filieres": filieres, "meta_title": "Listes à valider",
    })


@staff_requis
@require_POST
def valider_lieu(request, type_lieu, pk):
    """Valide une ville, un quartier ou une filière proposée par un membre (« Autre »)."""
    modeles = {"ville": Ville, "quartier": Quartier, "filiere": Filiere}
    modele = modeles.get(type_lieu)
    if modele is None:
        raise Http404
    objet = get_object_or_404(modele, pk=pk)
    objet.validee = True
    objet.save(update_fields=["validee"])
    messages.success(request, f"« {objet.nom} » est validé(e) : proposé(e) à tous les membres.")
    return redirect("comptes:gestion_listes")


@staff_requis
def carte_image(request, pk):
    profil = get_object_or_404(Profil, pk=pk)
    if not profil.carte:
        raise Http404
    reponse = FileResponse(profil.carte.open("rb"), content_type="image/jpeg")
    reponse["Cache-Control"] = "private, no-store"
    return reponse


@staff_requis
@require_POST
def valider(request, pk):
    profil = get_object_or_404(Profil.objects.select_related("utilisateur"), pk=pk)
    profil.statut_verification = Profil.VERIFIE
    # La pièce enregistrée correspond au type de compte : carte d'étudiant ou pièce d'identité.
    profil.type_verification = profil.type_compte
    profil.date_validation = timezone.now()
    profil.motif_refus = ""
    profil.supprimer_carte()  # la photo est supprimée dès la validation
    profil.save()
    send_mail(
        "Votre compte Ocabif est vérifié ✔",
        f"Bonjour {profil.utilisateur.first_name},\n\nVotre compte est validé : vous pouvez publier et contacter les vendeurs.\n{settings.SITE_URL}\n\n— L'équipe Ocabif",
        None, [profil.utilisateur.email], fail_silently=True,
    )
    messages.success(request, f"{profil.utilisateur.get_full_name() or profil.utilisateur.username} validé(e).")
    return redirect("comptes:gestion_validations")


@staff_requis
@require_POST
def refuser(request, pk):
    profil = get_object_or_404(Profil.objects.select_related("utilisateur"), pk=pk)
    form = RefusForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Indiquez un motif de refus.")
        return redirect("comptes:gestion_validations")
    profil.statut_verification = Profil.REFUSE
    profil.motif_refus = form.cleaned_data["motif"]
    profil.supprimer_carte()
    profil.save()
    send_mail(
        "Votre vérification Ocabif n'a pas pu aboutir",
        f"Bonjour {profil.utilisateur.first_name},\n\nMotif : {profil.motif_refus}\n"
        f"Vous pouvez renvoyer un dossier corrigé ici : {settings.SITE_URL}{reverse('comptes:verification')}\n\n— L'équipe Ocabif",
        None, [profil.utilisateur.email], fail_silently=True,
    )
    messages.info(request, "Dossier refusé ; le membre peut en renvoyer un.")
    return redirect("comptes:gestion_validations")


@staff_requis
def gestion_telephones(request):
    """Demandes de confirmation par message (parcours principal) et codes de secours, réservés à l'équipe."""
    q = request.GET.get("q", "").strip()
    maintenant = timezone.now()
    demandes = DemandeVerification.objects.filter(
        statut=DemandeVerification.EN_ATTENTE, expire_le__gt=maintenant,
        utilisateur__profil__telephone_verifie=False,
    ).select_related("utilisateur", "utilisateur__profil").order_by("cree_le")
    codes_qs = CodeVerification.objects.filter(
        utilise=False, expire_le__gt=maintenant, utilisateur__profil__telephone_verifie=False
    ).select_related("utilisateur", "utilisateur__profil").order_by("cree_le")
    if q:
        chiffres = re.sub(r"\D", "", q)
        demande_filtre = (
            Q(code__icontains=q) | Q(telephone__icontains=q)
            | Q(utilisateur__last_name__icontains=q) | Q(utilisateur__first_name__icontains=q) | Q(utilisateur__email__icontains=q)
        )
        code_filtre = Q(utilisateur__last_name__icontains=q) | Q(utilisateur__first_name__icontains=q) | Q(utilisateur__email__icontains=q)
        if len(chiffres) >= 4:
            demande_filtre |= Q(telephone__icontains=chiffres)
            code_filtre |= Q(utilisateur__profil__telephone__icontains=chiffres)
        demandes = demandes.filter(demande_filtre)
        codes_qs = codes_qs.filter(code_filtre)

    echeance = maintenant + timedelta(hours=settings.VERIF_PROVISOIRE_H)
    demandes_items = []
    for d in demandes:
        numero_whatsapp = re.sub(r"\D", "", d.utilisateur.profil.telephone)
        masquage = d.utilisateur.profil.date_inscription + timedelta(hours=settings.VERIF_PROVISOIRE_H)
        demandes_items.append({
            "objet": d, "telephone": d.telephone,
            "lien_whatsapp": f"https://wa.me/{numero_whatsapp}" if numero_whatsapp else "",
            "masquage_le": masquage, "masquage_dans": masquage - maintenant,
            "expiree_provisoire": masquage <= maintenant,
        })
    codes = []
    for entree in codes_qs:
        code = entree.lire_code_pour_equipe()
        if not code:
            continue
        telephone = entree.utilisateur.profil.telephone
        numero_whatsapp = re.sub(r"\D", "", telephone)
        message = (f"Bonjour {entree.utilisateur.first_name}, voici votre code de vérification OCABIF : {code}. "
                   f"Il est valable {settings.CODE_TEL_VALIDITE_MIN // 60} heures. Saisissez-le sur le site OCABIF.")
        codes.append({
            "objet": entree, "code": code, "telephone": telephone,
            "lien_whatsapp": f"https://wa.me/{numero_whatsapp}?text={quote(message)}" if numero_whatsapp else "",
        })
    return render(request, "comptes/gestion/telephones.html", {
        "demandes": demandes_items, "codes": codes, "q": q, "form_refus": RefusForm(),
        "meta_title": "Confirmations de téléphone",
    })


@staff_requis
@require_POST
def envoyer_code_secours(request, pk):
    """Numéro de l'expéditeur invisible : l'équipe émet un code à 6 chiffres et le transmet au membre."""
    demande = get_object_or_404(DemandeVerification, pk=pk, statut=DemandeVerification.EN_ATTENTE)
    if demande.utilisateur.profil.telephone_verifie:
        messages.info(request, "Téléphone déjà confirmé : aucune action nécessaire.")
        return redirect("comptes:gestion_telephones")
    code = CodeVerification.emettre(demande.utilisateur)
    if code is None:
        messages.error(request, "Impossible d'émettre un code (limite horaire ou délai de renvoi). Réessayez plus tard.")
    else:
        messages.success(request, f"Code de secours généré : transmettez-le au membre, il le saisira sur sa page de vérification.")
    return redirect("comptes:gestion_telephones")


@staff_requis
@require_POST
def refuser_code(request, pk):
    """Refus d'un code de secours : annonces masquées jusqu'à la correction du numéro et confirmation."""
    entree = get_object_or_404(CodeVerification.objects.select_related("utilisateur__profil"), pk=pk)
    form = RefusForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Indiquez un motif de refus.")
        return redirect("comptes:gestion_telephones")
    profil = entree.utilisateur.profil
    if profil.telephone_verifie:
        messages.info(request, "Téléphone déjà confirmé : le profil n'est pas modifié.")
        return redirect("comptes:gestion_telephones")
    entree.utilise = True
    entree.code_chiffre = ""
    entree.save(update_fields=["utilise", "code_chiffre"])
    profil.telephone_refuse = True
    profil.motif_refus_telephone = form.cleaned_data["motif"]
    profil.save(update_fields=["telephone_refuse", "motif_refus_telephone"])
    send_mail(
        "Votre code de vérification Ocabif a été refusé",
        f"Bonjour {entree.utilisateur.first_name},\n\nMotif : {profil.motif_refus_telephone}\n"
        f"Vous pouvez corriger votre numéro puis redemander une confirmation ici : "
        f"{settings.SITE_URL}{reverse('comptes:verification')}\n\n— L'équipe Ocabif",
        None, [entree.utilisateur.email], fail_silently=True,
    )
    messages.info(request, "Code refusé : le membre peut corriger son numéro et redemander une confirmation.")
    return redirect("comptes:gestion_telephones")


@staff_requis
@require_POST
def confirmer_telephone(request, pk):
    """Confirmer après avoir comparé le numéro de l'expéditeur du message avec le numéro attendu."""
    demande = get_object_or_404(DemandeVerification.objects.select_related("utilisateur__profil"), pk=pk, statut=DemandeVerification.EN_ATTENTE)
    if not demande.est_valide:
        messages.error(request, "Cette demande a expiré : le membre doit en générer une nouvelle.")
    elif not demande.confirmer(request.user):
        demande.refuser(request.user)
        messages.error(request, "Le numéro du profil a changé depuis la demande : demande refusée.")
    else:
        send_mail(
            "Votre téléphone est confirmé ✔",
            f"Bonjour {demande.utilisateur.first_name},\n\nVotre numéro {demande.telephone} est confirmé. "
            f"Vous pouvez dès maintenant publier, contacter les vendeurs et noter : la pièce justificative "
            f"(carte d'étudiant ou pièce d'identité) n'est demandée qu'au-delà de "
            f"{settings.ANNONCES_SANS_CARTE_MAX} annonces en ligne sans pièce vérifiée.\n{settings.SITE_URL}\n\n— L'équipe Ocabif",
            None, [demande.utilisateur.email], fail_silently=True,
        )
        mesure.enregistrer_evenement(demande.utilisateur, "signup")
        messages.success(request, f"{demande.telephone} confirmé pour {demande.utilisateur.get_full_name()}.")
    return redirect("comptes:gestion_telephones")


@staff_requis
@require_POST
def refuser_telephone(request, pk):
    """Refus d'une demande de confirmation (motif obligatoire) : contenus masqués jusqu'à confirmation d'un numéro corrigé."""
    demande = get_object_or_404(DemandeVerification.objects.select_related("utilisateur__profil"), pk=pk, statut=DemandeVerification.EN_ATTENTE)
    form = RefusForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Indiquez un motif de refus.")
        return redirect("comptes:gestion_telephones")
    profil = demande.utilisateur.profil
    if profil.telephone_verifie:
        demande.refuser(request.user)  # clôture la demande sans toucher au profil confirmé
        messages.info(request, "Téléphone déjà confirmé : le profil n'est pas modifié.")
        return redirect("comptes:gestion_telephones")
    demande.refuser(request.user)
    profil.telephone_refuse = True
    profil.motif_refus_telephone = form.cleaned_data["motif"]
    profil.save(update_fields=["telephone_refuse", "motif_refus_telephone"])
    CodeVerification.objects.filter(utilisateur=demande.utilisateur, utilise=False).update(utilise=True, code_chiffre="")
    DemandeVerification.objects.filter(
        utilisateur=demande.utilisateur, statut=DemandeVerification.EN_ATTENTE
    ).update(statut=DemandeVerification.REFUSEE, traite_le=timezone.now())
    send_mail(
        "Votre confirmation de téléphone Ocabif a été refusée",
        f"Bonjour {demande.utilisateur.first_name},\n\nMotif : {profil.motif_refus_telephone}\n"
        f"Vous pouvez corriger votre numéro puis renvoyer le message de confirmation ici : "
        f"{settings.SITE_URL}{reverse('comptes:verification')}\n\n— L'équipe Ocabif",
        None, [demande.utilisateur.email], fail_silently=True,
    )
    messages.info(request, "Demande refusée : le membre peut corriger son numéro et renvoyer le message.")
    return redirect("comptes:gestion_telephones")


@staff_requis
@require_POST
def renvoyer_evenement(request, pk):
    """Reprogramme l'envoi d'un événement Growth Copilot (jamais bloquant)."""
    evenement = get_object_or_404(EvenementGrowth, pk=pk)
    if evenement.statut != EvenementGrowth.ENVOYE:
        evenement.statut = EvenementGrowth.EN_ATTENTE
        evenement.prochaine_tentative = timezone.now()
        evenement.save(update_fields=["statut", "prochaine_tentative"])
        mesure.declencher_envoi(immediat=True)
        messages.success(request, "Renvoi programmé (en arrière-plan).")
    return redirect("comptes:gestion")


@staff_requis
@require_POST
def tester_connexion(request):
    """Bouton « Tester la connexion » vers Growth Copilot (/api/ping/)."""
    ok, message = mesure.tester_connexion()
    (messages.success if ok else messages.error)(request, message)
    return redirect("comptes:gestion")


@staff_requis
def gestion_signalements(request):
    signalements = Signalement.objects.filter(statut=Signalement.NOUVEAU).select_related(
        "auteur", "annonce__vendeur", "utilisateur", "avis__auteur", "avis__cible", "demande__auteur"
    )
    return render(request, "comptes/gestion/signalements.html", {"signalements": signalements, "meta_title": "Signalements"})


@staff_requis
@require_POST
def traiter_signalement(request, pk):
    signalement = get_object_or_404(Signalement, pk=pk)
    decision = request.POST.get("decision")
    if decision == "masquer":
        if signalement.annonce_id:
            Annonce.objects.filter(pk=signalement.annonce_id).update(statut=Annonce.SUSPENDUE, motif_suspension="signalement")
        elif signalement.demande_id:
            Demande.objects.filter(pk=signalement.demande_id).update(statut=Demande.SUSPENDUE, motif_suspension="signalement")
        elif signalement.avis_id:
            Avis.objects.filter(pk=signalement.avis_id).update(masque=True)
        signalement.statut = Signalement.TRAITE
    elif decision == "rejeter":
        signalement.statut = Signalement.REJETE
    else:
        signalement.statut = Signalement.TRAITE
    signalement.save(update_fields=["statut"])
    messages.success(request, "Signalement traité.")
    return redirect("comptes:gestion_signalements")


@staff_requis
def gestion_alertes(request):
    return render(request, "comptes/gestion/alertes.html", {
        "alertes": moderation.utilisateurs_a_surveiller(),
        "suspendus": Profil.objects.filter(suspendu=True).select_related("utilisateur"),
        "form": SuspensionForm(),
        "meta_title": "Alertes",
    })


@staff_requis
@require_POST
def avertir(request, pk):
    membre = get_object_or_404(User.objects.select_related("profil"), pk=pk)
    membre.profil.avertissements += 1
    membre.profil.save(update_fields=["avertissements"])
    send_mail(
        "Avertissement — Ocabif",
        f"Bonjour {membre.first_name},\n\nDes signalements ou des notes très basses nous incitent à vous demander de "
        f"respecter les règles de la communauté. Un nouveau problème pourrait entraîner la suspension de votre compte.\n\n— L'équipe Ocabif",
        None, [membre.email], fail_silently=True,
    )
    messages.success(request, "Avertissement envoyé.")
    return redirect("comptes:gestion_alertes")


@staff_requis
@require_POST
def suspendre(request, pk):
    membre = get_object_or_404(User.objects.select_related("profil"), pk=pk, is_staff=False)
    form = SuspensionForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Indiquez un motif.")
    else:
        moderation.suspendre_compte(membre, form.cleaned_data["motif"])
        messages.success(request, "Compte suspendu (réversible). Ses annonces sont mises en pause.")
    return redirect("comptes:gestion_alertes")


@staff_requis
@require_POST
def lever_suspension(request, pk):
    membre = get_object_or_404(User.objects.select_related("profil"), pk=pk)
    moderation.lever_suspension(membre)
    messages.success(request, "Suspension levée.")
    return redirect("comptes:gestion_alertes")
