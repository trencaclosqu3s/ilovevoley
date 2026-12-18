import json

from django.core.management.base import BaseCommand, CommandError

from ilovevoley.competitions.tasks_scraping import scrape_teams_task


class Command(BaseCommand):
    help = 'Ejecuta en primer plano la tarea scrape_teams: equipos de una liga registrada con la categoría indicada'

    def add_arguments(self, parser):
        parser.add_argument('--league-id', required=True, help='ID de la federación de la liga')
        parser.add_argument('--category', required=True, help='Categoría a asignar a los equipos (ej: "Senior")')
        parser.add_argument('--dry-run', action='store_true', help='Simular sin guardar en la base de datos')

    def handle(self, *args, **options):
        result = scrape_teams_task.apply(kwargs={
            'league_id': options['league_id'],
            'category_name': options['category'],
            'dry_run': options['dry_run'],
        }).get()
        self.stdout.write(json.dumps(result, indent=2, ensure_ascii=False, default=str))
        if result.get('status') == 'error':
            raise CommandError(result.get('message', 'Error en el scraping de equipos'))
