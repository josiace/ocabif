"""Listes de départ (pays, villes maliennes, filières) et reprise des comptes existants.

Les comptes créés à l'époque Bamako passent sur pays = Mali ; leur ancienne
faculté (code) devient une filière de la nouvelle liste partagée.
"""
from django.db import migrations

PAYS = [
    ("ML", "Mali"), ("BF", "Burkina Faso"), ("BJ", "Bénin"), ("CI", "Côte d'Ivoire"),
    ("GN", "Guinée"), ("NE", "Niger"), ("SN", "Sénégal"), ("TG", "Togo"), ("MR", "Mauritanie"),
    ("NG", "Nigeria"), ("GH", "Ghana"), ("CM", "Cameroun"), ("TD", "Tchad"), ("CF", "Centrafrique"),
    ("GA", "Gabon"), ("CG", "Congo-Brazzaville"), ("CD", "République démocratique du Congo"),
    ("KE", "Kenya"), ("TZ", "Tanzanie"), ("UG", "Ouganda"), ("RW", "Rwanda"), ("ET", "Éthiopie"),
    ("ZA", "Afrique du Sud"), ("ZM", "Zambie"), ("ZW", "Zimbabwe"), ("MW", "Malawi"),
    ("MZ", "Mozambique"), ("AO", "Angola"), ("MG", "Madagascar"), ("MU", "Maurice"),
    ("MA", "Maroc"), ("DZ", "Algérie"), ("TN", "Tunisie"), ("EG", "Égypte"), ("LY", "Libye"),
    ("SD", "Soudan"), ("FR", "France"), ("BE", "Belgique"), ("CH", "Suisse"), ("LU", "Luxembourg"),
    ("CA", "Canada"), ("US", "États-Unis"), ("GB", "Royaume-Uni"), ("IE", "Irlande"),
    ("DE", "Allemagne"), ("ES", "Espagne"), ("IT", "Italie"), ("PT", "Portugal"),
    ("NL", "Pays-Bas"), ("SE", "Suède"), ("NO", "Norvège"), ("DK", "Danemark"), ("FI", "Finlande"),
    ("PL", "Pologne"), ("AT", "Autriche"), ("GR", "Grèce"), ("RO", "Roumanie"), ("UA", "Ukraine"),
    ("RU", "Russie"), ("TR", "Turquie"), ("CN", "Chine"), ("IN", "Inde"), ("PK", "Pakistan"),
    ("BD", "Bangladesh"), ("ID", "Indonésie"), ("MY", "Malaisie"), ("SG", "Singapour"),
    ("JP", "Japon"), ("KR", "Corée du Sud"), ("VN", "Viêt Nam"), ("PH", "Philippines"),
    ("SA", "Arabie saoudite"), ("AE", "Émirats arabes unis"), ("QA", "Qatar"), ("KW", "Koweït"),
    ("BR", "Brésil"), ("AR", "Argentine"), ("MX", "Mexique"), ("CO", "Colombie"),
    ("AU", "Australie"), ("NZ", "Nouvelle-Zélande"),
]

VILLES_MALI = ["Bamako", "Sikasso", "Ségou", "Kayes", "Mopti", "Koutiala", "Sikoro", "Kalabancoro"]

FACULTES_ANCIENNES = {
    "FMOS": "Médecine — FMOS (Faculté de Médecine et d'Odonto-Stomatologie)",
    "FAPH": "Pharmacie — FAPH (Faculté de Pharmacie)",
    "FST": "Sciences et Techniques — FST",
    "FSEG": "Économie et Gestion — FSEG (Faculté des Sciences Économiques et de Gestion)",
    "DROIT": "Droit et Sciences politiques",
    "LETTRES": "Lettres, Langues et Sciences humaines",
    "INGENIEUR": "École d'ingénieurs / Informatique",
    "GESTION": "Institut de gestion / Commerce",
}


def semer(apps, edition):
    Pays = apps.get_model("comptes", "Pays")
    Ville = apps.get_model("comptes", "Ville")
    Filiere = apps.get_model("comptes", "Filiere")
    Profil = apps.get_model("comptes", "Profil")

    codes = {code: Pays.objects.create(code=code, nom=nom).pk for code, nom in PAYS}
    for nom in VILLES_MALI:
        Ville.objects.create(pays_id=codes["ML"], nom=nom)
    for nom in FACULTES_ANCIENNES.values():
        Filiere.objects.get_or_create(nom=nom)

    for profil in Profil.objects.filter(pays__isnull=True):
        profil.pays_id = codes["ML"]
        if profil.faculte in FACULTES_ANCIENNES:
            profil.filiere = Filiere.objects.get(nom=FACULTES_ANCIENNES[profil.faculte])
        profil.save(update_fields=["pays", "filiere"])


class Migration(migrations.Migration):

    dependencies = [
        ("comptes", "0009_filiere_pays_alter_profil_faculte_profil_filiere_and_more"),
    ]

    operations = [
        migrations.RunPython(semer, migrations.RunPython.noop),
    ]
