import json

from django.core.management.base import BaseCommand, CommandError

from ilovevoley.competitions.tasks_scraping import scrape_league_task


class Command(BaseCommand):
    help = 'Ejecuta en primer plano la tarea scrape_league para una liga'

    def add_arguments(self, parser):
        parser.add_argument('--league-id', required=True, help='ID de la federación de la liga a scrapear')
        parser.add_argument('--round', type=int, help='Jornada específica para endpoints que lo requieran')

    def handle(self, *args, **options):
        result = scrape_league_task.apply(
            kwargs={'league_id': options['league_id'], 'round_number': options['round']},
        ).get()
        self.stdout.write(json.dumps(result, indent=2, ensure_ascii=False, default=str))
        if result.get('status') == 'error':
            raise CommandError(result['message'])
