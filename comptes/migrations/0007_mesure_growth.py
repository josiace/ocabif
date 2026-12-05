from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ("comptes", "0006_verification_provisoire"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="profil",
            name="source_inscription",
            field=models.CharField(blank=True, default="", max_length=60, verbose_name="source d'inscription"),
        ),
        migrations.AddField(
            model_name="profil",
            name="contenu_inscription",
            field=models.CharField(blank=True, default="", max_length=60, verbose_name="contenu (utm_content)"),
        ),
        migrations.AddField(
            model_name="profil",
            name="campagne_inscription",
            field=models.CharField(blank=True, default="", max_length=100, verbose_name="campagne (utm_campaign)"),
        ),
        migrations.CreateModel(
            name="VisiteJour",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("jour", models.DateField(db_index=True, default=django.utils.timezone.localdate)),
                ("source", models.CharField(db_index=True, max_length=60, verbose_name="source")),
                ("total", models.PositiveIntegerField(default=0, verbose_name="visites")),
            ],
            options={
                "verbose_name": "visites d'un jour (source)",
                "verbose_name_plural": "visites d'un jour (source)",
                "ordering": ["-jour", "-total"],
                "constraints": [
                    models.UniqueConstraint(fields=("jour", "source"), name="visite_unique_par_jour_et_source"),
                ],
            },
        ),
        migrations.CreateModel(
            name="EvenementGrowth",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(max_length=20, verbose_name="type d'événement")),
                ("event_id", models.CharField(max_length=40, unique=True, verbose_name="identifiant d'événement")),
                ("code", models.CharField(blank=True, default="", max_length=60, verbose_name="code de campagne (utm_content)")),
                ("statut", models.CharField(choices=[("en_attente", "En attente"), ("envoye", "Envoyé"), ("echec", "Échec")], db_index=True, default="en_attente", max_length=10)),
                ("tentatives", models.PositiveSmallIntegerField(default=0)),
                ("derniere_erreur", models.CharField(blank=True, default="", max_length=200, verbose_name="dernière erreur")),
                ("prochaine_tentative", models.DateTimeField(blank=True, null=True)),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                ("envoye_le", models.DateTimeField(blank=True, null=True)),
                ("utilisateur", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="evenements_growth", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "événement Growth Copilot",
                "verbose_name_plural": "événements Growth Copilot",
                "ordering": ["-cree_le"],
            },
        ),
    ]
