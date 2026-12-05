"""Rattachement des annonces existantes aux listes : pays/ville/quartier.

Aucune donnée n'est supprimée : les valeurs non reconnues restent dans `ville_texte` et
`lieu` (visibles en affichage de secours) et sont listées par la commande `lieux_non_reconnus`.
"""
from django.db import migrations


def cle(nom):
    from django.utils.text import slugify

    return slugify(nom or "")


def rattacher(apps, edition):
    Annonce = apps.get_model("annonces", "Annonce")
    Demande = apps.get_model("demandes", "Demande")
    Ville = apps.get_model("comptes", "Ville")
    Quartier = apps.get_model("comptes", "Quartier")
    Profil = apps.get_model("comptes", "Profil")

    villes = {(v.pays_id, cle(v.nom)): v.pk for v in Ville.objects.all()}
    quartiers = {(q.ville_id, cle(q.nom)): q.pk for q in Quartier.objects.all()}

    def traiter(objets, champ_vendeur):
        for objet in objets.select_related(champ_vendeur):
            profil = Profil.objects.filter(utilisateur_id=getattr(objet, champ_vendeur + "_id")).first()
            pays_id = objet.pays_id or (profil.pays_id if profil else None)
            ville_pk = None
            if pays_id and objet.ville_texte:
                ville_pk = villes.get((pays_id, cle(objet.ville_texte)))
                if ville_pk is None:  # la ville existe peut-être sous un autre pays : on tente sans le pays
                    ville_pk = villes.get((None, cle(objet.ville_texte)))
            updates = []
            if pays_id and objet.pays_id != pays_id:
                objet.pays_id = pays_id
                updates.append("pays")
            if ville_pk and objet.ville_id != ville_pk:
                objet.ville_id = ville_pk
                updates.append("ville")
            if ville_pk and objet.lieu:
                quartier_pk = quartiers.get((ville_pk, cle(objet.lieu)))
                if quartier_pk and objet.quartier_id != quartier_pk:
                    objet.quartier_id = quartier_pk
                    updates.append("quartier")
            if updates:
                objet.save(update_fields=updates)

    traiter(Annonce.objects.all(), "vendeur")
    traiter(Demande.objects.all(), "auteur")


class Migration(migrations.Migration):

    dependencies = [
        ("annonces", "0002_lieux"),
        ("comptes", "0015_quartiers_bamako"),
        ("demandes", "0002_lieux"),
    ]

    operations = [
        migrations.RunPython(rattacher, migrations.RunPython.noop),
    ]
