from django.core.management.base import BaseCommand

from avis.services import reveler_avis_echus


class Command(BaseCommand):
    help = "Rend visibles les avis dont le délai de révélation (7 jours) est écoulé. À lancer chaque jour (cron)."

    def handle(self, *args, **options):
        n = reveler_avis_echus()
        self.stdout.write(self.style.SUCCESS(f"{n} avis révélé(s)."))
