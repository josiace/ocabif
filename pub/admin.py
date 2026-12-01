from django.contrib import admin

from .models import CarteProjet


@admin.register(CarteProjet)
class CarteProjetAdmin(admin.ModelAdmin):
    list_display = ("titre", "emplacement", "actif", "ordre", "clics")
    list_filter = ("emplacement", "actif")
    list_editable = ("actif", "ordre")
