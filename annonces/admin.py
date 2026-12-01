from django.contrib import admin

from .models import Annonce, Categorie, PhotoAnnonce


@admin.register(Categorie)
class CategorieAdmin(admin.ModelAdmin):
    list_display = ("nom", "parent", "slug", "ordre")
    list_filter = ("parent",)
    prepopulated_fields = {"slug": ("nom",)}
    search_fields = ("nom",)


class PhotoInline(admin.TabularInline):
    model = PhotoAnnonce
    extra = 0


@admin.register(Annonce)
class AnnonceAdmin(admin.ModelAdmin):
    list_display = ("titre", "vendeur", "categorie", "prix", "statut", "vues", "date_publication")
    list_filter = ("statut", "categorie", "etat")
    search_fields = ("titre", "description", "vendeur__email")
    inlines = [PhotoInline]
    actions = ["suspendre", "remettre_en_ligne"]

    @admin.action(description="Suspendre les annonces sélectionnées")
    def suspendre(self, request, queryset):
        queryset.filter(statut=Annonce.PUBLIEE).update(statut=Annonce.SUSPENDUE, motif_suspension="admin")

    @admin.action(description="Remettre en ligne (annonces suspendues)")
    def remettre_en_ligne(self, request, queryset):
        queryset.filter(statut=Annonce.SUSPENDUE).update(statut=Annonce.PUBLIEE, motif_suspension="")
