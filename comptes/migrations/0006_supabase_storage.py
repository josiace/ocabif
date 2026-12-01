# Migration des cartes étudiantes vers le bucket Supabase privé.
import config.storage_backends
from django.db import migrations, models
import comptes.models


class Migration(migrations.Migration):

    dependencies = [
        ("comptes", "0005_codeverification_code_chiffre"),
    ]

    operations = [
        migrations.AlterField(
            model_name="profil",
            name="carte",
            field=models.FileField(
                blank=True,
                null=True,
                storage=config.storage_backends.SupabaseStorage(
                    bucket_name="cartes-etudiants", public=False
                ),
                upload_to=comptes.models.chemin_carte,
            ),
        ),
    ]
