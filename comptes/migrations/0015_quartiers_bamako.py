"""Villes et filières existantes validées ; préremplissage des principaux quartiers de Bamako."""
from django.db import migrations

QUARTIERS_BAMAKO = [
    "ACI 2000", "Badalabougou", "Baco Djicoroni", "Bagadadji", "Banankabougou", "Bolibana",
    "Boulkassoumbougou", "Daoudabougou", "Djélibougou", "Djicoroni", "Faladié", "Garantiguibougou",
    "Hamdallaye", "Kalaban Coura", "Kalabancoro", "Korofina", "Lafiabougou", "Magnambougou",
    "Médina-Coura", "Missira", "Niamakoro", "Niaréla", "Point G", "Quinzambougou",
    "Sabalibougou", "Sébénikoro", "Sikoro", "Sogoniko", "Sotuba", "Torokorobougou", "Yirimadio",
]


def semer(apps, edition):
    Ville = apps.get_model("comptes", "Ville")
    Quartier = apps.get_model("comptes", "Quartier")
    Filiere = apps.get_model("comptes", "Filiere")

    # Toutes les villes et filières créées avant l'ouverture : elles étaient déjà partagées avec tous.
    Ville.objects.update(validee=True)
    Filiere.objects.update(validee=True)

    bamako = Ville.objects.filter(pays__code="ML", nom="Bamako").first()
    if bamako:
        for nom in QUARTIERS_BAMAKO:
            Quartier.objects.get_or_create(ville=bamako, nom=nom, defaults={"validee": True})


class Migration(migrations.Migration):

    dependencies = [
        ("comptes", "0014_lieux"),
    ]

    operations = [
        migrations.RunPython(semer, migrations.RunPython.noop),
    ]
