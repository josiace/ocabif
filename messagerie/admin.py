from django.contrib import admin

from .models import Conversation, Message


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    readonly_fields = ("expediteur", "destinataire", "texte", "est_systeme", "date", "lu")
    can_delete = False


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    """Consultation pour arbitrer les litiges."""

    list_display = ("id", "annonce", "acheteur", "statut", "motif_fermeture", "derniere_activite")
    list_filter = ("statut",)
    search_fields = ("annonce__titre", "acheteur__email")
    inlines = [MessageInline]
