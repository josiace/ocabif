from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("comptes", "0004_verification_message"),
    ]

    operations = [
        migrations.AddField(
            model_name="codeverification",
            name="code_chiffre",
            field=models.TextField(blank=True, default="", editable=False),
        ),
    ]
