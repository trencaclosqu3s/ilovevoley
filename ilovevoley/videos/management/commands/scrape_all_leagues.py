import json
import time

from django.core.management.base import BaseCommand, CommandError

from ilovevoley.competitions.tasks_scraping import _active_leagues, scrape_league_stats_task


class Command(BaseCommand):
    help = 'Scrapea en primer plano todas las ligas activas (la tarea scrape_all_leagues las encola en Celery)'

    def add_arguments(self, parser):
        parser.add_argument('--round', type=int, help='Jornada específica para endpoints que lo requieran')
        parser.add_argument('--delay', type=float, default=2.0, help='Segundos de espera entre ligas (default: 2.0)')
        parser.add_argument('--category', help='Filtrar solo ligas de una categoría específica')

    def handle(self, *args, **options):
        league_pks = list(_active_leagues(options['category']).values_list('pk', flat=True))
        if not league_pks:
            raise CommandError('No se encontraron ligas activas')

        errors = 0
        for i, league_pk in enumerate(league_pks):
            if i:
                time.sleep(options['delay'])
            stats = scrape_league_stats_task.apply(args=(league_pk, options['round'])).get()
            errors += not stats.get('success')
            self.stdout.write(json.dumps(stats, ensure_ascii=False, default=str))

        self.stdout.write(f'Ligas: {len(league_pks)}, con errores: {errors}')
