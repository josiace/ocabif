from django.contrib import admin

from .models import Avis, Vente


@admin.register(Vente)
class VenteAdmin(admin.ModelAdmin):
    list_display = ("id", "annonce", "vendeur", "acheteur", "date", "annulee")
    list_filter = ("annulee",)
    search_fields = ("annonce__titre", "vendeur__email", "acheteur__email")


@admin.register(Avis)
class AvisAdmin(admin.ModelAdmin):
    list_display = ("id", "auteur", "cible", "etoiles", "visible", "masque", "date_creation")
    list_filter = ("visible", "masque", "etoiles")
    search_fields = ("commentaire", "auteur__email", "cible__email")
    actions = ["masquer", "demasquer"]

    @admin.action(description="Masquer les avis sélectionnés (abus)")
    def masquer(self, request, queryset):
        queryset.update(masque=True)

    @admin.action(description="Ré-afficher les avis sélectionnés")
    def demasquer(self, request, queryset):
        queryset.update(masque=False)
