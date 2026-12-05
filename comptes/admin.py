from django.contrib import admin, messages
from django.utils import timezone

from . import moderation
from .models import CanalVerification, DemandeVerification, Filiere, Pays, Profil, Quartier, Signalement, Ville


@admin.register(Pays)
class PaysAdmin(admin.ModelAdmin):
    list_display = ("code", "nom", "devise")
    search_fields = ("nom", "code")


@admin.register(Ville)
class VilleAdmin(admin.ModelAdmin):
    list_display = ("nom", "pays", "validee")
    list_filter = ("pays", "validee")
    search_fields = ("nom",)


@admin.register(Quartier)
class QuartierAdmin(admin.ModelAdmin):
    list_display = ("nom", "ville", "validee")
    list_filter = ("ville__pays", "ville", "validee")
    search_fields = ("nom", "ville__nom")


@admin.register(Filiere)
class FiliereAdmin(admin.ModelAdmin):
    list_display = ("nom", "validee")
    list_filter = ("validee",)
    search_fields = ("nom",)


@admin.register(Profil)
class ProfilAdmin(admin.ModelAdmin):
    list_display = ("utilisateur", "telephone", "telephone_verifie", "filiere", "pays", "ville", "quartier", "statut_verification", "suspendu", "avertissements", "date_inscription")
    list_filter = ("statut_verification", "telephone_verifie", "suspendu", "pays", "ville", "filiere")
    search_fields = ("utilisateur__email", "utilisateur__first_name", "utilisateur__last_name", "telephone")
    readonly_fields = ("date_inscription", "date_soumission", "date_validation", "date_suspension", "carte")
    actions = ["valider", "suspendre", "lever_suspension"]

    @admin.action(description="Marquer comme vérifié (supprime la photo de la carte)")
    def valider(self, request, queryset):
        for profil in queryset:
            profil.statut_verification = Profil.VERIFIE
            profil.date_validation = timezone.now()
            if profil.telephone_verifie and profil.date_confirmation_telephone is None:
                profil.date_confirmation_telephone = profil.date_validation
            profil.supprimer_carte()
            profil.save()
        self.message_user(request, f"{queryset.count()} profil(s) validé(s).", messages.SUCCESS)

    def save_model(self, request, obj, form, change):
        if "telephone_verifie" in form.changed_data and obj.telephone_verifie and obj.date_confirmation_telephone is None:
            obj.date_confirmation_telephone = timezone.now()
        super().save_model(request, obj, form, change)

    @admin.action(description="Suspendre le compte (annonces mises en pause)")
    def suspendre(self, request, queryset):
        for profil in queryset.select_related("utilisateur").filter(utilisateur__is_staff=False):
            moderation.suspendre_compte(profil.utilisateur, "Suspendu par l'administration")

    @admin.action(description="Lever la suspension")
    def lever_suspension(self, request, queryset):
        for profil in queryset.select_related("utilisateur"):
            moderation.lever_suspension(profil.utilisateur)


@admin.register(Signalement)
class SignalementAdmin(admin.ModelAdmin):
    list_display = ("id", "motif", "type_cible", "auteur", "statut", "date_creation")
    list_filter = ("statut", "motif")
    search_fields = ("details", "auteur__email")


@admin.register(CanalVerification)
class CanalVerificationAdmin(admin.ModelAdmin):
    """Numéros WhatsApp / SMS (Orange, Malitel…) où les membres envoient leur code. Changez-les ici à tout moment."""

    list_display = ("type", "operateur", "numero", "actif", "ordre")
    list_editable = ("actif", "ordre")
    list_filter = ("type", "operateur", "actif")


@admin.register(DemandeVerification)
class DemandeVerificationAdmin(admin.ModelAdmin):
    list_display = ("code", "utilisateur", "telephone", "statut", "cree_le", "expire_le", "traite_par")
    list_filter = ("statut",)
    search_fields = ("code", "telephone", "utilisateur__email")
    readonly_fields = ("utilisateur", "code", "telephone", "cree_le", "expire_le", "traite_le", "traite_par")
