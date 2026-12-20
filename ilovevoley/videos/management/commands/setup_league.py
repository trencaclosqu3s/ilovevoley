from django.core.management.base import BaseCommand, CommandError
from ilovevoley.core.models import Season
from ilovevoley.competitions.models import League


class Command(BaseCommand):
    help = ('Configura una nueva liga. Los endpoints los crea la señal al crear la liga '
            '(no en amistosas); una liga ya existente no se repara')

    def add_arguments(self, parser):
        parser.add_argument(
            '--name',
            type=str,
            required=True,
            help='Nombre de la liga'
        )
        parser.add_argument(
            '--federation-id',
            type=str,
            required=True,
            help='ID de la federación (usado en las URLs)'
        )
        parser.add_argument(
            '--season',
            type=str,
            required=True,
            help='Temporada (ej: 2024-25)'
        )
        parser.add_argument(
            '--competition-type',
            type=str,
            choices=['regular', 'playoff', 'cup', 'friendly'],
            default='regular',
            help='Tipo de competición'
        )
        parser.add_argument(
            '--base-url',
            type=str,
            default='https://www.voleibolib.net',
            help='URL base del sitio de la federación'
        )
        parser.add_argument(
            '--match-format',
            type=str,
            choices=['standard', 'alevin_balear', 'tournament_3sets', 'custom'],
            default='standard',
            help='Formato de partido para esta liga'
        )
        parser.add_argument(
            '--custom-max-sets',
            type=int,
            help='Máximo de sets (solo si formato es personalizado)'
        )
        parser.add_argument(
            '--custom-sets-to-win',
            type=int,
            help='Sets necesarios para ganar (solo si formato es personalizado)'
        )

    def handle(self, *args, **options):
        name = options['name']
        federation_id = options['federation_id']
        season = Season.objects.resolve(options['season'])
        competition_type = options['competition_type']
        base_url = options['base_url']
        match_format = options['match_format']
        custom_max_sets = options.get('custom_max_sets')
        custom_sets_to_win = options.get('custom_sets_to_win')

        # Validar parámetros personalizados
        if match_format == 'custom':
            if not custom_max_sets or not custom_sets_to_win:
                self.stdout.write(
                    self.style.ERROR('Para formato personalizado, debes especificar --custom-max-sets y --custom-sets-to-win')
                )
                return
        
        # Crear o actualizar la liga
        league_data = {
            'name': name,
            'competition_type': competition_type,
            'base_url': base_url,
            'match_format': match_format,
            'is_active': True
        }
        
        if match_format == 'custom':
            league_data['custom_max_sets'] = custom_max_sets
            league_data['custom_sets_to_win'] = custom_sets_to_win
        
        league, created = League.objects.get_or_create(
            federation_id=federation_id,
            season=season,
            defaults=league_data
        )

        if created:
            self.stdout.write(
                self.style.SUCCESS(f'Liga creada: {league.name} (formato: {league.get_match_format_display()})')
            )
        else:
            self.stdout.write(
                self.style.WARNING(f'Liga ya existe: {league.name}')
            )

        # Los endpoints por defecto los crea la señal post_save de League (videos/signals.py).
        endpoints = ', '.join(league.endpoints.values_list('endpoint_type', flat=True)) or 'ninguno'
        self.stdout.write(f'Endpoints: {endpoints}')

        self.stdout.write(
            self.style.SUCCESS(
                f'Liga {league.name} configurada correctamente.\n'
                f'Para hacer scraping ejecuta:\n'
                f'python manage.py scrape_league --league-id {federation_id}'
            )
        )