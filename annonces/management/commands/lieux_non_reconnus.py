"""Liste les annonces et recherches dont la ville ou le quartier n'a pas été reconnu.

Après la migration de rattachement, ces objets gardent leur ancien texte dans
`ville_texte` / `lieu`. Cette commande aide l'équipe à créer les villes et quartiers
manquants (admin ou page Gestion › Listes) puis à corriger les objets concernés.
"""
from django.core.management.base import BaseCommand
from django.db.models import Q

from demandes.models import Demande

from annonces.models import Annonce


class Command(BaseCommand):
    help = "Liste les valeurs de ville/quartier non reconnues (annonces et recherches)."

    def handle(self, *args, **options):
        total_villes, total_quartiers = set(), set()
        for modele, champ_vendeur in ((Annonce, "vendeur"), (Demande, "auteur")):
            objets = modele.objects.filter(Q(ville=None) & ~Q(ville_texte="") | Q(quartier=None) & ~Q(lieu=""))
            total = objets.count()
            if total == 0:
                self.stdout.write(f"{modele._meta.verbose_name} : aucune valeur non reconnue.")
                continue
            self.stdout.write(f"{modele._meta.verbose_name} : {total} objet(s) avec une valeur non reconnue :")
            for objet in objets.select_related(champ_vendeur)[:50]:
                if not objet.ville_id and objet.ville_texte:
                    total_villes.add(objet.ville_texte)
                if not objet.quartier_id and objet.lieu:
                    total_quartiers.add(objet.lieu)
                self.stdout.write(
                    f"  - [{objet.pk}] {objet.titre} — ville : « {objet.ville_texte} », quartier : « {objet.lieu} » "
                    f"({getattr(objet, champ_vendeur).email})"
                )
            if total > 50:
                self.stdout.write(f"  … et {total - 50} autre(s).")

        self.stdout.write("")
        self.stdout.write("Villes en texte libre non rattachées :")
        for valeur in sorted(total_villes):
            self.stdout.write(f"  - {valeur}")
        self.stdout.write("Quartiers en texte libre non rattachés :")
        for valeur in sorted(total_quartiers):
            self.stdout.write(f"  - {valeur}")
