from django.db import migrations, models
from django.utils import timezone


def reprise_anciennes(apps, edition):
    """Renseigne date_confirmation_telephone pour les profils déjà confirmés :
    date de la première demande de vérification confirmée, sinon date de validation."""
    Profil = apps.get_model("comptes", "Profil")
    DemandeVerification = apps.get_model("comptes", "DemandeVerification")
    for profil in Profil.objects.filter(telephone_verifie=True, date_confirmation_telephone__isnull=True):
        premiere = (
            DemandeVerification.objects.filter(utilisateur=profil.utilisateur, statut="confirmee")
            .order_by("traite_le").values_list("traite_le", flat=True).first()
        )
        profil.date_confirmation_telephone = premiere or profil.date_validation
        profil.save(update_fields=["date_confirmation_telephone"])


class Migration(migrations.Migration):

    dependencies = [
        ("comptes", "0007_mesure_growth"),
    ]

    operations = [
        migrations.AddField(
            model_name="profil",
            name="date_confirmation_telephone",
            field=models.DateTimeField(blank=True, help_text="Renseignée à toute confirmation du téléphone (message, code de secours, administration).", null=True, verbose_name="date de confirmation du téléphone"),
        ),
        migrations.RunPython(reprise_anciennes, migrations.RunPython.noop),
    ]
