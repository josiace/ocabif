from django.core.management.base import BaseCommand
from django.utils.text import slugify

from annonces.models import Categorie

# (nom, description SEO, introduction SEO, [sous-catégories])
CATEGORIES = [
    ("Livres et cours", "Livres universitaires, manuels et polycopiés d'occasion à Bamako : médecine, droit, économie, sciences.",
     "Retrouvez les livres et supports de cours que d'autres étudiants n'utilisent plus : atlas d'anatomie, manuels de pharmacologie, codes juridiques, annales corrigées. Moins chers qu'en librairie, et souvent annotés par des étudiants de votre promotion.",
     ["Livres de médecine", "Livres de pharmacie", "Droit et économie", "Sciences et techniques", "Annales et polycopiés"]),
    ("Matériel de médecine", "Blouses, stéthoscopes, tensiomètres et matériel de dissection d'occasion entre étudiants en santé.",
     "Blouses, stéthoscopes, boîtes de dissection, tensiomètres : le matériel dont les étudiants en santé n'ont besoin que quelques années. Achetez d'occasion auprès de vrais étudiants vérifiés.",
     []),
    ("Téléphones et électronique", "Téléphones, ordinateurs portables, écouteurs et accessoires d'occasion à Bamako.",
     "Smartphones, ordinateurs portables, chargeurs, casques : l'électronique d'occasion proposée par des étudiants. Vérifiez toujours l'objet en main propre avant de payer.",
     ["Téléphones", "Ordinateurs", "Accessoires"]),
    ("Vêtements et chaussures", "Vêtements, boubous, chaussures et sacs d'occasion à Bamako, vendus par des étudiants.",
     "Vêtements, tenues, chaussures et sacs d'occasion en bon état, entre étudiants.", []),
    ("Maison et mobilier", "Mobilier, électroménager et équipement de chambre d'occasion pour étudiants à Bamako.",
     "Lit, bureau, ventilateur, réfrigérateur, bouilloire : équipez votre chambre ou votre studio à petit prix, ou revendez ce dont vous n'avez plus besoin en fin d'année.",
     ["Mobilier", "Électroménager"]),
    ("Sport, musique et loisirs", "Instruments de musique, équipement sportif, jeux et loisirs d'occasion entre étudiants.",
     "Guitares, claviers, ballons, jeux : tout ce qui rend la vie étudiante plus agréable.", []),
    ("Transport", "Vélos, motos et accessoires d'occasion pour étudiants à Bamako.",
     "Vélos, motos, casques et accessoires pour vos trajets entre le campus et la maison.", []),
    ("Autres", "Autres objets d'occasion proposés par des étudiants vérifiés au Mali.", "", []),
]


class Command(BaseCommand):
    help = "Crée les catégories de départ (idempotent)."

    def handle(self, *args, **options):
        cree = 0
        for ordre, (nom, description, intro, enfants) in enumerate(CATEGORIES):
            parent, nouveau = Categorie.objects.get_or_create(
                slug=slugify(nom), defaults={"nom": nom, "description_seo": description[:160], "intro_seo": intro, "ordre": ordre},
            )
            cree += nouveau
            for sous_ordre, enfant in enumerate(enfants):
                _, nouveau = Categorie.objects.get_or_create(
                    slug=slugify(enfant), defaults={"nom": enfant, "parent": parent, "ordre": sous_ordre,
                                                     "description_seo": f"{enfant} d'occasion à Bamako, entre étudiants vérifiés."},
                )
                cree += nouveau
        self.stdout.write(self.style.SUCCESS(f"{cree} catégorie(s) créée(s)."))
