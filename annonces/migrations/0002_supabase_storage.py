# Migration de l'emplacement des photos vers le stockage Supabase.
from django.db import migrations, models
import config.storage_backends


class Migration(migrations.Migration):

    dependencies = [
        ("annonces", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="photoannonce",
            name="image",
            field=models.ImageField(
                storage=config.storage_backends.SupabaseStorage(
                    bucket_name="annonces", public=True
                ),
                upload_to="annonces/%Y/%m/",
            ),
        ),
    ]
