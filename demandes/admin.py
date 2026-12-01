from django.contrib import admin

from .models import Demande, Proposition


@admin.register(Demande)
class DemandeAdmin(admin.ModelAdmin):
    list_display = ("titre", "auteur", "categorie", "budget_max", "statut", "expire_le", "vues", "date_creation")
    list_filter = ("statut", "categorie")
    search_fields = ("titre", "description", "auteur__email")
    date_hierarchy = "date_creation"


@admin.register(Proposition)
class PropositionAdmin(admin.ModelAdmin):
    list_display = ("demande", "annonce", "date")
