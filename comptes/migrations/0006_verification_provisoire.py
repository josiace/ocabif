from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("comptes", "0005_codeverification_code_chiffre"),
    ]

    operations = [
        migrations.AddField(
            model_name="profil",
            name="telephone_refuse",
            field=models.BooleanField(default=False, help_text="L'équipe a refusé le dernier code : annonces masquées jusqu'à la confirmation d'un numéro corrigé.", verbose_name="téléphone refusé"),
        ),
        migrations.AddField(
            model_name="profil",
            name="motif_refus_telephone",
            field=models.CharField(blank=True, default="", max_length=200, verbose_name="motif du refus du téléphone"),
        ),
        migrations.AlterField(
            model_name="profil",
            name="motif_refus_telephone",
            field=models.CharField(blank=True, default="", max_length=200, verbose_name="motif du refus du téléphone"),
        ),
        migrations.AddField(
            model_name="profil",
            name="publications_sans_carte",
            field=models.PositiveSmallIntegerField(default=0, help_text="Total cumulé : supprimer ou vendre une annonce ne redonne pas de place.", verbose_name="publications sans carte"),
        ),
    ]
