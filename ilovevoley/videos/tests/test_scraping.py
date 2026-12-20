from unittest.mock import MagicMock, patch
from django.test import TestCase
from django.utils import timezone

from ilovevoley.competitions.scraping.parsers import StandingsParser
from ilovevoley.competitions.scraping.rfevb import RFEVBPhaseParser, RFEVBTeamsParser


# ---------------------------------------------------------------------------
# Fixtures HTML (ISO-8859-1 ya decodificado, como devuelve requests.text)
# ---------------------------------------------------------------------------

PHASE_HTML = """<!doctype html>
<html>
<head><meta charset='iso-8859-1'></head>
<body>
<div class="card">
  <h4> Grupo A</h4>
  <table class="table table-responsive">
    <tr>
      <th>1</th>
      <td>AD Eliocroca - CV Sant Josep</td>
      <td>27/05/26 (17:00)</td>
      <td>Pabellón Ciudad Deportiva</td>
      <td>3 - 1</td>
      <td>(25-20/25-18/20-25/25-22/0-0)</td>
    </tr>
    <tr>
      <th>2</th>
      <td>#= 1 Grupo B - #= 2 Grupo C</td>
      <td>28/05/26 (09:30)</td>
      <td>Pabellón Ciudad Deportiva</td>
      <td>0 - 0</td>
      <td>(0-0/0-0/0-0/0-0/0-0)</td>
    </tr>
    <tr>
      <th>3</th>
      <td>CV Oviedo - CD Las Viñas</td>
      <td>27/05/26 (19:00)</td>
      <td>Pabellón Ciudad Deportiva</td>
      <td>0 - 0</td>
      <td>(0-0/0-0/0-0/0-0/0-0)</td>
    </tr>
  </table>
  <table width="80%">
    <thead>
      <tr>
        <th colspan="2">CLASIFICACIÓN</th>
        <th>Ptos</th><th>J</th><th>G3</th><th>G2</th>
        <th>P1</th><th>P0</th><th>SF</th><th>SC</th><th>PF</th><th>PC</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>1</td>
        <td><img src="http://intranet.rfevb.com/clubes/logos/web/cl00922.png" width=30 height=30> AD Eliocroca</td>
        <td>3</td><td>1</td><td>1</td><td>0</td><td>0</td><td>0</td><td>3</td><td>1</td><td>75</td><td>65</td>
      </tr>
      <tr>
        <td>2</td>
        <td><img src="http://intranet.rfevb.com/clubes/logos/web/cl00263.png" width=30 height=30> CV Sant Josep</td>
        <td>0</td><td>1</td><td>0</td><td>0</td><td>0</td><td>1</td><td>1</td><td>3</td><td>65</td><td>75</td>
      </tr>
    </tbody>
  </table>
</div>
<div class="card">
  <h4> 1 al 16</h4>
  <table class="table table-responsive">
    <tr>
      <th>49</th>
      <td>#= 1 Grupo A - #= 2 Grupo H</td>
      <td>29/05/26 (11:30)</td>
      <td>Pabellón Ciudad Deportiva</td>
      <td>0 - 0</td>
      <td>(0-0/0-0/0-0/0-0/0-0)</td>
    </tr>
  </table>
</div>
</body>
</html>"""

TEAMS_HTML = """<!doctype html>
<html>
<head><meta charset='iso-8859-1'></head>
<body>
<table class="table table-responsive">
  <tbody>
    <tr>
      <td>1</td>
      <td><img src="http://intranet.rfevb.com/clubes/logos/web/cl00922.png" width=30 height=30></td>
      <td>AD Eliocroca (MURCIA)</td>
      <td>A1</td>
    </tr>
    <tr>
      <td>2</td>
      <td><img src="http://intranet.rfevb.com/clubes/logos/web/cl00263.png" width=30 height=30></td>
      <td>CV Sant Josep (BALEARES)</td>
      <td>A2</td>
    </tr>
  </tbody>
</table>
</body>
</html>"""


# ---------------------------------------------------------------------------
# RFEVBPhaseParser tests
# ---------------------------------------------------------------------------

class RFEVBPhaseParserTests(TestCase):

    def _make_parser(self):
        mock_league = MagicMock()
        mock_league.match_format = 'standard'
        return RFEVBPhaseParser(mock_league)

    def test_phase_groups_parsed_with_names(self):
        result = self._make_parser().parse_content(PHASE_HTML)
        self.assertEqual(len(result['groups']), 2)
        self.assertEqual(result['groups'][0]['name'], 'Grupo A')
        self.assertEqual(result['groups'][1]['name'], '1 al 16')

    def test_placeholder_group_has_no_matches_or_standings(self):
        result = self._make_parser().parse_content(PHASE_HTML)
        grupo_1al16 = result['groups'][1]
        self.assertEqual(grupo_1al16['matches'], [])
        self.assertEqual(grupo_1al16['standings'], [])

    def test_placeholder_match_filtered_out(self):
        result = self._make_parser().parse_content(PHASE_HTML)
        grupo_a = result['groups'][0]
        match_numbers = [m['rfevb_match_number'] for m in grupo_a['matches']]
        self.assertNotIn(2, match_numbers)  # placeholder filtered
        self.assertIn(1, match_numbers)
        self.assertIn(3, match_numbers)

    def test_finished_match_parsed_correctly(self):
        result = self._make_parser().parse_content(PHASE_HTML)
        match = result['groups'][0]['matches'][0]  # match 1: 3-1
        self.assertEqual(match['rfevb_match_number'], 1)
        self.assertEqual(match['home_team_name'], 'AD Eliocroca')
        self.assertEqual(match['away_team_name'], 'CV Sant Josep')
        self.assertEqual(match['home_score'], 3)
        self.assertEqual(match['away_score'], 1)
        self.assertEqual(match['status'], 'finished')
        self.assertEqual(match['venue'], 'Pabellón Ciudad Deportiva')
        self.assertEqual(match['match_date'].year, 2026)
        self.assertEqual(match['match_date'].month, 5)
        self.assertEqual(match['match_date'].day, 27)
        self.assertEqual(match['match_date'].hour, 17)
        self.assertEqual(match['match_date'].minute, 0)

    def test_scheduled_match_has_none_scores(self):
        result = self._make_parser().parse_content(PHASE_HTML)
        match = result['groups'][0]['matches'][1]  # match 3: 0-0
        self.assertIsNone(match['home_score'])
        self.assertIsNone(match['away_score'])
        self.assertEqual(match['status'], 'scheduled')

    def test_standings_parsed_correctly(self):
        parser = self._make_parser()
        result = parser.parse_content(PHASE_HTML)
        standings = result['groups'][0]['standings']
        self.assertEqual(len(standings), 2)
        first = standings[0]
        self.assertEqual(first['position'], 1)
        self.assertEqual(first['team_name'], 'AD Eliocroca')
        self.assertEqual(first['total_points'], 3)
        self.assertEqual(first['played'], 1)
        self.assertEqual(first['won'], 1)    # G3=1, G2=0
        self.assertEqual(first['lost'], 0)   # P1=0, P0=0
        self.assertEqual(first['wins_3_0'], 1)  # stored as G3
        self.assertEqual(first['wins_3_2'], 0)  # G2
        self.assertEqual(first['losses_2_3'], 0)  # P1
        self.assertEqual(first['losses_0_3'], 0)  # P0
        self.assertEqual(first['sets_for'], 3)
        self.assertEqual(first['sets_against'], 1)
        self.assertEqual(first['points_for'], 75)
        self.assertEqual(first['points_against'], 65)


class ParseFedDatetimeTests(TestCase):
    def test_sin_hora_queda_a_medianoche_como_hora_pendiente(self):
        """Sin HORA el partido queda a 00:00, que la app muestra como «hora pendiente»."""
        from ilovevoley.competitions.scraping.base import parse_fed_datetime

        dt = timezone.localtime(parse_fed_datetime('24/10/2025'))
        self.assertEqual((dt.year, dt.month, dt.day, dt.hour, dt.minute), (2025, 10, 24, 0, 0))


class StandingsParserTests(TestCase):
    """voleibolib no fija el orden de columnas: la liga 7990 publica `PG PP NP`."""

    HTML = """<table class="clasificacion">
<tr><th></th><th>Equipo</th><th>PJ</th><th>PG</th><th>PP</th><th>NP</th><th>JF</th><th>JC</th>
<th>TF</th><th>TC</th><th>PT</th><th>G3</th><th>G2</th><th>P1</th><th>P0</th></tr>
<tr><td>3.</td><td>CAIXA COLONYA CV MANACOR</td><td>11</td><td>6</td><td>4</td><td>1</td><td>19</td>
<td>15</td><td>703</td><td>632</td><td>17</td><td>5</td><td>1</td><td>0</td><td>4</td></tr>
</table>"""

    def test_maps_columns_by_header_name(self):
        row = StandingsParser(MagicMock()).parse_content(self.HTML)['standings'][0]
        self.assertEqual(row['position'], 3)
        self.assertEqual(row['played'], 11)
        self.assertEqual(row['won'], 6)
        self.assertEqual(row['lost'], 4)  # no la columna NP
        self.assertEqual(row['total_points'], 17)
        # G3 agrupa 3-0 y 3-1; P0 agrupa 0-3 y 1-3
        self.assertEqual(row['wins_3_0'], 5)
        self.assertEqual(row['wins_3_2'], 1)
        self.assertEqual(row['losses_2_3'], 0)
        self.assertEqual(row['losses_0_3'], 4)
        self.assertNotIn('wins_3_1', row)


# ---------------------------------------------------------------------------
# RFEVBTeamsParser tests
# ---------------------------------------------------------------------------

class RFEVBTeamsParserTests(TestCase):

    def _make_parser(self):
        return RFEVBTeamsParser(MagicMock())

    def test_teams_parsed_strips_region_and_extracts_logo(self):
        result = self._make_parser().parse_content(TEAMS_HTML)
        self.assertEqual(len(result['teams']), 2)
        self.assertIn('AD Eliocroca', result['teams'])
        self.assertIn('CV Sant Josep', result['teams'])
        self.assertNotIn('AD Eliocroca (MURCIA)', result['teams'])
        self.assertEqual(
            result['teams']['AD Eliocroca'],
            'http://intranet.rfevb.com/clubes/logos/web/cl00922.png',
        )


# ---------------------------------------------------------------------------
# scrape_rfevb_fase command tests
# ---------------------------------------------------------------------------

from unittest.mock import patch, MagicMock
from django.core.management import call_command
from io import StringIO

from ilovevoley.core.models import Season
from ilovevoley.competitions.models import League, Match, Standing
from ilovevoley.teams.models import Team
from ilovevoley.core.models import Category


class ScrapeRFEVBFaseCommandTests(TestCase):

    def setUp(self):
        self.category = Category.objects.create(name='Infantil Masculino')

        self.parent_league = League.objects.create(
            name='CEIM 2025-26',
            federation_id='ceim_2526',
            season=Season.objects.resolve('2025-26'),
            competition_type='cup',
            match_format='standard',
            visibility_type='main',
            is_our_team_related=True,
        )
        self.parent_league.categories.add(self.category)

        self.sub_league = League.objects.create(
            name='CEIM 2025-26 - Grupo A',
            federation_id='ceim_2526_grupo_a',
            season=Season.objects.resolve('2025-26'),
            competition_type='cup',
            match_format='standard',
            visibility_type='main',
            is_our_team_related=True,
            parent_league=self.parent_league,
            phase_name='Grupo A',
        )

        self.team_home = Team.objects.create(
            name='AD Eliocroca',
            federation_id='ceim_2526_a1',
            is_active=True,
        )
        self.team_away = Team.objects.create(
            name='CV Sant Josep',
            federation_id='ceim_2526_a2',
            is_active=True,
        )
        self.team_oviedo = Team.objects.create(
            name='CV Oviedo',
            federation_id='ceim_2526_c2',
            is_active=True,
        )
        self.team_viñas = Team.objects.create(
            name='CD Las Viñas',
            federation_id='ceim_2526_c4',
            is_active=True,
        )

        # Match preexistente sin federation_id (creado por create_ceim_2526)
        from django.utils import timezone as tz
        from datetime import datetime
        from zoneinfo import ZoneInfo
        MADRID = ZoneInfo('Europe/Madrid')
        self.existing_match = Match.objects.create(
            league=self.sub_league,
            home_team=self.team_home,
            away_team=self.team_away,
            match_date=datetime(2026, 5, 27, 17, 0, tzinfo=MADRID),
            status='scheduled',
        )

    def _run_command(self, fase_ids='2193', dry_run=False):
        """Ejecuta el comando mockeando las llamadas HTTP."""
        out = StringIO()
        with patch(
            'ilovevoley.competitions.services.rfevb_service.RFEVBPhaseParser.fetch_content',
            return_value=PHASE_HTML,
        ), patch(
            'ilovevoley.competitions.services.rfevb_service.RFEVBTeamsParser.fetch_content',
            return_value=TEAMS_HTML,
        ):
            call_command(
                'scrape_rfevb_fase',
                competition_id=9041,
                fase_ids=fase_ids,
                parent_league='ceim_2526',
                dry_run=dry_run,
                delay=0,
                stdout=out,
            )
        return out.getvalue()

    def test_existing_match_updated_with_result(self):
        self._run_command()
        self.existing_match.refresh_from_db()
        self.assertEqual(self.existing_match.home_score, 3)
        self.assertEqual(self.existing_match.away_score, 1)
        self.assertEqual(self.existing_match.status, 'finished')

    def test_existing_match_anchored_with_federation_id(self):
        self._run_command()
        self.existing_match.refresh_from_db()
        self.assertEqual(self.existing_match.federation_id, 'rfevb_9041_1')

    def test_scheduled_match_created_for_oviedo_viñas(self):
        self._run_command()
        match = Match.objects.filter(
            league=self.sub_league,
            home_team=self.team_oviedo,
            away_team=self.team_viñas,
        ).first()
        self.assertIsNotNone(match)
        self.assertEqual(match.status, 'scheduled')
        self.assertEqual(match.federation_id, 'rfevb_9041_3')

    def test_subleague_found_by_phase_name(self):
        """El comando encuentra la sub-liga existente por phase_name, no crea una nueva."""
        self._run_command()
        count = League.objects.filter(parent_league=self.parent_league).count()
        self.assertEqual(count, 1)  # solo la sub-liga 'Grupo A' ya existente

    def test_standings_updated(self):
        self._run_command()
        standing = Standing.objects.filter(
            league=self.sub_league, team=self.team_home
        ).first()
        self.assertIsNotNone(standing)
        self.assertEqual(standing.total_points, 3)
        self.assertEqual(standing.position, 1)
        self.assertEqual(standing.played, 1)
        self.assertEqual(standing.won, 1)
        self.assertEqual(standing.sets_for, 3)
        self.assertEqual(standing.sets_against, 1)

    def test_team_logo_updated(self):
        self.assertFalse(self.team_home.logo_url)
        self._run_command()
        self.team_home.refresh_from_db()
        self.assertEqual(
            self.team_home.logo_url,
            'http://intranet.rfevb.com/clubes/logos/web/cl00922.png',
        )

    def test_dry_run_makes_no_changes(self):
        self._run_command(dry_run=True)
        self.existing_match.refresh_from_db()
        self.assertIsNone(self.existing_match.home_score)
        self.assertEqual(self.existing_match.status, 'scheduled')

    def test_second_call_is_idempotent(self):
        self._run_command()
        self._run_command()
        count = Match.objects.filter(
            league=self.sub_league,
            federation_id__startswith='rfevb_9041_',
        ).count()
        # Solo los 2 partidos reales del Grupo A (match 1 y match 3)
        self.assertEqual(count, 2)


# ---------------------------------------------------------------------------
# Celery tasks tests
# ---------------------------------------------------------------------------

class ScrapeRFEVBCompetitionTaskTests(TestCase):

    def setUp(self):
        self.category = Category.objects.get_or_create(name='Infantil Masculino')[0]
        self.parent_league = League.objects.create(
            name='CEIM 2025-26',
            federation_id='ceim_2526_task_test',
            season=Season.objects.resolve('2025-26'),
            competition_type='cup',
            match_format='standard',
            visibility_type='main',
            is_our_team_related=True,
        )

    @patch('ilovevoley.competitions.tasks_rfevb.scrape_rfevb_fases')
    @patch('ilovevoley.competitions.tasks_rfevb.scrape_rfevb_final_classification')
    def test_task_triggers_final_classification_when_all_done(self, mock_final, mock_scrape):
        from ilovevoley.competitions.tasks_rfevb import scrape_rfevb_competition
        mock_scrape.return_value = {'matches_found': 0, 'created': 0, 'updated': 0,
                                    'skipped': 0, 'errors': []}
        # No hay partidos pendientes (BD vacía para esta liga)
        scrape_rfevb_competition(9041, [2193], 'ceim_2526_task_test')
        mock_final.delay.assert_called_once_with(9041, 'ceim_2526_task_test')

    @patch('ilovevoley.competitions.tasks_rfevb.scrape_rfevb_fases')
    @patch('ilovevoley.competitions.tasks_rfevb.scrape_rfevb_final_classification')
    def test_task_does_not_trigger_final_when_pending_matches(self, mock_final, mock_scrape):
        from ilovevoley.competitions.tasks_rfevb import scrape_rfevb_competition
        from datetime import datetime
        from zoneinfo import ZoneInfo
        # Crear un partido pendiente
        sub = League.objects.create(
            name='Grupo A', federation_id='ceim_2526_task_test_grupo_a',
            season=Season.objects.resolve('2025-26'), competition_type='cup', match_format='standard',
            visibility_type='main', is_our_team_related=True,
            parent_league=self.parent_league, phase_name='Grupo A',
        )
        t1 = Team.objects.create(name='TeamX', federation_id='task_test_tx', is_active=True)
        t2 = Team.objects.create(name='TeamY', federation_id='task_test_ty', is_active=True)
        Match.objects.create(
            league=sub, home_team=t1, away_team=t2,
            match_date=datetime(2026, 5, 27, 17, 0, tzinfo=ZoneInfo('Europe/Madrid')),
            status='scheduled',
        )
        mock_scrape.return_value = {'matches_found': 1, 'created': 0, 'updated': 0,
                                    'skipped': 0, 'errors': []}
        scrape_rfevb_competition(9041, [2193], 'ceim_2526_task_test')
        mock_final.delay.assert_not_called()

    @patch('ilovevoley.competitions.tasks_rfevb.scrape_rfevb_fases')
    @patch('ilovevoley.competitions.tasks_rfevb.scrape_rfevb_final_classification')
    def test_task_does_not_trigger_final_when_parent_league_missing(self, mock_final, mock_scrape):
        """Sin liga padre no hay dónde mirar partidos pendientes: no se lanza la final."""
        from ilovevoley.competitions.tasks_rfevb import scrape_rfevb_competition
        mock_scrape.return_value = {'matches_found': 0, 'created': 0, 'updated': 0,
                                    'skipped': 0, 'errors': []}
        result = scrape_rfevb_competition(9041, [2193], 'nonexistent')
        self.assertNotIn('error', result)
        mock_final.delay.assert_not_called()


# ---------------------------------------------------------------------------
# JSON unified match processing tests
# ---------------------------------------------------------------------------

class ProcessJsonMatchesUnifiedTests(TestCase):

    def setUp(self):
        from ilovevoley.competitions.scraping.federation import FederationScraper
        self.category = Category.objects.create(name='Juvenil')
        self.league = League.objects.create(
            name='Juvenil Masculino',
            federation_id='8246',
            season=Season.objects.resolve('2026-27'),
            competition_type='regular',
            match_format='standard',
            visibility_type='main',
        )
        self.league.categories.add(self.category)
        self.home_team = Team.objects.create(
            name='CLUB VOLEIBOL EIVISSA',
            federation_id='8246_club_voleibol_eivissa',
            category=self.category,
            is_active=True,
        )
        self.away_team = Team.objects.create(
            name='CD MESTRAL IBIZA VOLEY',
            federation_id='8246_cd_mestral_ibiza_voley',
            category=self.category,
            is_active=True,
        )
        self.scraper = FederationScraper(self.league)

    def test_updates_existing_match_when_date_or_time_changed(self):
        from zoneinfo import ZoneInfo
        from datetime import datetime

        # Match was previously saved with 10:00
        old_date = datetime(2026, 10, 3, 10, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        existing_match = Match.objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=old_date,
            federation_id='85843',
            status='scheduled',
        )

        # JSON brings the match with ID 85843, but time changed to 12:00
        partidos_data = [{
            'ID': 85843,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'Campo': 'Es Viver',
            'Municipio': 'Eivissa',
            'TORNEO': 8246,
        }]

        created, updated = self.scraper._process_json_matches_unified(
            self.league, partidos_data, 'Juvenil', '8246', '1'
        )

        self.assertEqual(created, 0)
        self.assertEqual(updated, 1)
        existing_match.refresh_from_db()
        expected_date = datetime(2026, 10, 3, 12, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        self.assertEqual(existing_match.match_date, expected_date)
        self.assertEqual(existing_match.venue, 'Es Viver')

    def test_guarda_arbitros_y_delegado_al_crear_y_al_actualizar(self):
        """El flujo unificado es el único que escribe árbitros y delegado desde #704."""
        partido = {
            'ID': 85900, 'ELOCAL': 'CLUB VOLEIBOL EIVISSA', 'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026', 'HORA': '12:00', 'TORNEO': 8246,
            'arbitro1': 'Ana Pons', 'delegado': 'Joan Mari',
        }
        self.scraper._process_json_matches_unified(self.league, [partido], 'Juvenil', '8246', '1')
        match = Match.objects.get(federation_id='85900')
        self.assertEqual((match.referee1, match.delegate), ('Ana Pons', 'Joan Mari'))

        self.scraper._process_json_matches_unified(
            self.league, [{**partido, 'arbitro1': 'Pep Torres'}], 'Juvenil', '8246', '1'
        )
        match.refresh_from_db()
        self.assertEqual(match.referee1, 'Pep Torres')

    def test_updates_existing_withdrawn_match_by_federation_id(self):
        from zoneinfo import ZoneInfo
        from datetime import datetime

        match_date = datetime(2026, 10, 3, 12, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        existing_match = Match.all_objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=match_date,
            federation_id='85843',
            status='withdrawn',
        )

        partidos_data = [{
            'ID': 85843,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'TORNEO': 8246,
        }]

        created, updated = self.scraper._process_json_matches_unified(
            self.league, partidos_data, 'Juvenil', '8246', '1'
        )

        self.assertEqual(created, 0)
        self.assertEqual(updated, 1)
        existing_match.refresh_from_db()
        self.assertEqual(existing_match.status, 'scheduled')

    def test_does_not_reactivate_withdrawn_match_while_team_inactive(self):
        """El JSON no debe resucitar un partido retirado si el equipo sigue inactivo (#235)."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        self.home_team.is_active = False
        self.home_team.save(update_fields=['is_active'])

        match_date = datetime(2026, 10, 3, 12, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        existing_match = Match.all_objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=match_date,
            federation_id='85843',
            status='withdrawn',
        )

        partidos_data = [{
            'ID': 85843,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'TORNEO': 8246,
        }]

        self.scraper._process_json_matches_unified(
            self.league, partidos_data, 'Juvenil', '8246', '1'
        )

        existing_match.refresh_from_db()
        self.assertEqual(existing_match.status, 'withdrawn')
        from ilovevoley.competitions.models import MatchChangeLog
        self.assertEqual(
            MatchChangeLog.objects.filter(match=existing_match, change_type='status').count(), 0
        )

    def test_withdrawn_match_by_id_hands_id_and_acta_to_visible_twin(self):
        """Caso real (#6690): el id apunta a una fila oculta con la variante inactiva del equipo
        y el calendario visible, sin id, nunca recibía el acta."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        stale_home = Team.objects.create(
            name='CLUB VOLEIBOL EIVISSA', federation_id='2325_club_voleibol_eivissa',
            category=self.category, is_active=False,
        )
        match_date = datetime(2026, 10, 3, 12, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        hidden = Match.all_objects.create(
            league=self.league, home_team=stale_home, away_team=self.away_team,
            match_date=match_date, federation_id='85843', status='withdrawn',
        )
        visible = Match.objects.create(
            league=self.league, home_team=self.home_team, away_team=self.away_team,
            match_date=match_date, status='finished', home_score=3, away_score=0,
        )

        self.scraper._process_json_matches_unified(self.league, [{
            'ID': 85843, 'ELOCAL': 'CLUB VOLEIBOL EIVISSA', 'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026', 'HORA': '12:00', 'TORNEO': 8246,
            'RESULTADO_LOCAL': 3, 'RESULTADO_VISITANTE': 0, 'acta_html': 'acta_11166.html',
        }], 'Juvenil', '8246', '1')

        visible.refresh_from_db()
        hidden.refresh_from_db()
        self.assertEqual(visible.federation_id, '85843')
        self.assertTrue(visible.acta_html.endswith('/85843/acta_11166.html'))
        self.assertIsNone(hidden.federation_id)
        self.assertEqual(hidden.acta_html, '')

    def test_withdrawn_match_keeps_its_id_when_visible_twin_is_ambiguous(self):
        """Con dos candidatos el id no se mueve a ciegas: mejor un acta perdida que en el cruce equivocado."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        other_away = Team.objects.create(
            name='OTRO CLUB', federation_id='8246_otro_club', category=self.category, is_active=True,
        )
        match_date = datetime(2026, 10, 3, 12, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        hidden = Match.all_objects.create(
            league=self.league, home_team=self.home_team, away_team=self.away_team,
            match_date=match_date, federation_id='85843', status='withdrawn',
            acta_html='https://voleibolib.federatio.com/actas/85843/acta_1.html',
        )
        for away in (self.away_team, other_away):
            Match.objects.create(
                league=self.league, home_team=self.home_team, away_team=away,
                match_date=match_date, status='scheduled',
            )

        self.assertEqual(self.scraper._visible_twin(hidden), hidden)
        hidden.refresh_from_db()
        self.assertEqual(hidden.federation_id, '85843')
        self.assertFalse(Match.objects.filter(federation_id='85843').exists())

    def test_find_team_by_name_prefers_this_leagues_team_over_older_season(self):
        """Mismo nombre en varias temporadas: la fila de la liga gana al pk más bajo (#566)."""
        old = Team.objects.create(
            name='RAFAL VELL', federation_id='2325_rafal_vell', category=self.category, is_active=False,
        )
        current = Team.objects.create(
            name='RAFAL VELL', federation_id='8246_rafal_vell', category=self.category, is_active=True,
        )
        self.assertLess(old.pk, current.pk)

        self.assertEqual(self.scraper._find_team_by_name('RAFAL VELL', self.league), current)
        self.assertEqual(self.scraper._find_similar_team('RAFAL VELL'), current)

    def test_links_federation_id_to_existing_match_without_id_on_same_day(self):
        from zoneinfo import ZoneInfo
        from datetime import datetime

        # Match was previously created from HTML calendar without federation_id, e.g. at 00:00
        old_date = datetime(2026, 10, 3, 0, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        existing_match = Match.objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=old_date,
            federation_id=None,
            status='scheduled',
            round_number=3,
        )

        partidos_data = [{
            'ID': 85843,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'TORNEO': 8246,
        }]

        created, updated = self.scraper._process_json_matches_unified(
            self.league, partidos_data, 'Juvenil', '8246', '1'
        )

        self.assertEqual(created, 0)
        self.assertEqual(updated, 1)
        existing_match.refresh_from_db()
        self.assertEqual(existing_match.federation_id, '85843')
        # Preserves original round_number if JSON defaulted to 1
        self.assertEqual(existing_match.round_number, 3)
        # Total matches in DB should remain 1, no duplicate created
        self.assertEqual(Match.all_objects.count(), 1)

    def test_creates_match_with_canonical_acta_url_from_relative_json_value(self):
        """El JSON federativo sirve sólo 'acta_XXXX.html'; debe guardarse la URL canónica completa."""
        partidos_data = [{
            'ID': 85846,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'TORNEO': 8246,
            'acta_html': 'acta_10932.html',
        }]

        created, updated = self.scraper._process_json_matches_unified(
            self.league, partidos_data, 'Juvenil', '8246', '1'
        )

        self.assertEqual(created, 1)
        match = Match.objects.get(federation_id='85846')
        self.assertEqual(
            match.acta_html,
            'https://voleibolib.federatio.com/actas/85846/acta_10932.html',
        )

    def test_updates_match_with_canonical_acta_url_and_preserves_existing(self):
        """Normaliza el acta al actualizar y no borra el acta oficial si un JSON posterior viene sin ella."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        match_date = datetime(2026, 10, 3, 12, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        match = Match.objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=match_date,
            federation_id='85846',
            status='scheduled',
        )

        partidos_data = [{
            'ID': 85846,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'TORNEO': 8246,
            'acta_html': 'acta_10932.html',
        }]

        self.scraper._process_json_matches_unified(
            self.league, partidos_data, 'Juvenil', '8246', '1'
        )
        match.refresh_from_db()
        self.assertEqual(
            match.acta_html,
            'https://voleibolib.federatio.com/actas/85846/acta_10932.html',
        )

        # Segundo scrape donde el JSON no envía acta (p. ej. campo vacío o ausente):
        partidos_data_sin_acta = [{
            'ID': 85846,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'TORNEO': 8246,
            'acta_html': '',
        }]
        self.scraper._process_json_matches_unified(
            self.league, partidos_data_sin_acta, 'Juvenil', '8246', '1'
        )
        match.refresh_from_db()
        self.assertEqual(
            match.acta_html,
            'https://voleibolib.federatio.com/actas/85846/acta_10932.html',
        )

    def test_persists_federation_comment_and_sponsor_name_only_when_different(self):
        """Regla de #373: el comentario se persiste (y se vacía si la federación lo retira);
        ELOCALPAT solo va a sponsor_name si difiere del nombre base."""
        partido = {
            'ID': 85850,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA',
            'ELOCALPAT': 'CLUB VOLEIBOL EIVISSA',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'EVISITANTEPAT': 'MESTRAL IBIZA - HOTEL SOL',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'TORNEO': 8246,
            'COMENTARIO': 'Aplazado por lluvia',
        }

        self.scraper._process_json_matches_unified(self.league, [partido], 'Juvenil', '8246', '1')
        match = Match.objects.get(federation_id='85850')
        self.assertEqual(match.federation_comment, 'Aplazado por lluvia')
        self.home_team.refresh_from_db()
        self.away_team.refresh_from_db()
        self.assertEqual(self.home_team.sponsor_name, '')
        self.assertEqual(self.away_team.sponsor_name, 'MESTRAL IBIZA - HOTEL SOL')

        self.scraper._process_json_matches_unified(
            self.league, [{**partido, 'COMENTARIO': None}], 'Juvenil', '8246', '1'
        )
        match.refresh_from_db()
        self.assertEqual(match.federation_comment, '')

        # La federación retira el patrocinio: PAT vuelve a ser igual al nombre base.
        self.scraper._process_json_matches_unified(
            self.league, [{**partido, 'EVISITANTEPAT': 'CD MESTRAL IBIZA VOLEY'}], 'Juvenil', '8246', '1'
        )
        self.away_team.refresh_from_db()
        self.assertEqual(self.away_team.sponsor_name, '')

    def test_find_team_by_name_prefers_active_standing_team_over_inactive_base_name(self):
        """Regla de #660: cuando un equipo tiene fila activa en la clasificación con patrocinador
        (ej. 'CLUB VOLEIBOL EIVISSA SERVICIOS PALAU') y existe una fila previa inactiva con el nombre
        base ('CLUB VOLEIBOL EIVISSA'), la búsqueda por JSON con sponsor_name o nombre base resuelve
        al equipo activo de Standing para no crear partidos duplicados ni bucles de retirada."""
        from ilovevoley.competitions.models import Standing

        inactive_base = Team.objects.create(
            name='CV EIVISSA',
            federation_id='8246_cv_eivissa',
            category=self.category,
            is_active=False,
        )
        active_standing = Team.objects.create(
            name='CV EIVISSA SERVICIOS PALAU',
            federation_id='8246_cv_eivissa_servicios_palau',
            category=self.category,
            is_active=True,
        )
        Standing.objects.create(league=self.league, team=active_standing, position=1)

        # 1. Búsqueda con base y sponsor
        found_with_sponsor = self.scraper._find_team_by_name(
            'CV EIVISSA', self.league, sponsor_name='CV EIVISSA SERVICIOS PALAU'
        )
        self.assertEqual(found_with_sponsor, active_standing)

        # 2. Búsqueda con solo el nombre base: gracias al word-overlap contra equipos en Standing,
        # debe preferir el equipo activo de la clasificación frente a la fila inactiva
        found_base_only = self.scraper._find_team_by_name('CV EIVISSA', self.league)
        self.assertEqual(found_base_only, active_standing)

    def test_process_json_matches_unified_preserves_existing_venue_when_incoming_is_empty(self):
        """Regla de #660: el JSON unificado no debe sobreescribir con vacío la sede ni el municipio
        existentes si en el JSON entrante vienen en blanco o ausentes."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        match_date = datetime(2026, 10, 3, 12, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        match = Match.objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=match_date,
            federation_id='85855',
            status='scheduled',
            venue='Pav. Son Angelats',
            city='Sóller',
            field_address='C/ Son Angelats s/n',
        )

        partidos_data = [{
            'ID': 85855,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'Campo': '',
            'Municipio': '',
            'Direccion': '',
            'TORNEO': 8246,
        }]

        created, updated = self.scraper._process_json_matches_unified(
            self.league, partidos_data, 'Juvenil', '8246', '1'
        )
        self.assertEqual(created, 0)
        self.assertEqual(updated, 1)

        match.refresh_from_db()
        self.assertEqual(match.venue, 'Pav. Son Angelats')
        self.assertEqual(match.city, 'Sóller')
        self.assertEqual(match.field_address, 'C/ Son Angelats s/n')

    def test_process_json_matches_unified_does_not_demote_active_team_to_inactive(self):
        """Regla de #660: si el partido ya tiene asignado un equipo activo, el scraper JSON no debe
        degradarlo a un equipo homónimo inactivo."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        inactive_home = Team.objects.create(
            name='CLUB VOLEIBOL EIVISSA INACTIVO',
            federation_id='8246_eivissa_inact',
            category=self.category,
            is_active=False,
        )

        match_date = datetime(2026, 10, 3, 12, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        match = Match.objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=match_date,
            federation_id='85860',
            status='scheduled',
        )

        partidos_data = [{
            'ID': 85860,
            'ELOCAL': 'CLUB VOLEIBOL EIVISSA INACTIVO',
            'EVISITANTE': 'CD MESTRAL IBIZA VOLEY',
            'FECHA': '03/10/2026',
            'HORA': '12:00',
            'TORNEO': 8246,
        }]

        self.scraper._process_json_matches_unified(
            self.league, partidos_data, 'Juvenil', '8246', '1'
        )

        match.refresh_from_db()
        self.assertEqual(match.home_team, self.home_team)


# ---------------------------------------------------------------------------
# Intercambio de localía federativa (#485): reutilizar sin duplicar en espejo
# ---------------------------------------------------------------------------


class SwappedHomeAwayMatchingTests(TestCase):
    """Cuando la federación da la vuelta a local/visitante de un partido ya
    programado, la sincronización debe reutilizar la fila existente (aunque venga
    sin federation_id) o retirar el duplicado en espejo de ejecuciones anteriores."""

    def setUp(self):
        from ilovevoley.competitions.scraping.federation import FederationScraper
        self.category = Category.objects.create(name='Juvenil')
        self.league = League.objects.create(
            name='Superliga 2026-27',
            federation_id='8246',
            season=Season.objects.resolve('2026-27'),
            competition_type='regular',
            match_format='standard',
            visibility_type='main',
        )
        self.league.categories.add(self.category)
        self.home_team = Team.objects.create(
            name='CV SANT JOSEP',
            federation_id='8246_cv_sant_josep',
            category=self.category,
            is_active=True,
        )
        self.away_team = Team.objects.create(
            name='CBM MANACOR',
            federation_id='8246_cbm_manacor',
            category=self.category,
            is_active=True,
        )
        self.scraper = FederationScraper(self.league)

    def _process(self, partidos_data):
        return self.scraper._process_json_matches_unified(
            self.league, partidos_data, 'Juvenil', '8246', '1'
        )

    def test_reuses_scheduled_match_with_swapped_home_away(self):
        """Cruce programado sin id que la federación invierte: se reutiliza en sitio."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        old_date = datetime(2026, 10, 17, 0, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        existing_match = Match.objects.create(
            league=self.league,
            home_team=self.away_team,
            away_team=self.home_team,
            match_date=old_date,
            federation_id=None,
            status='scheduled',
        )

        partidos_data = [{
            'ID': 89852,
            'ELOCAL': 'CV SANT JOSEP',
            'EVISITANTE': 'CBM MANACOR',
            'FECHA': '17/10/2026',
            'HORA': '17:00',
            'TORNEO': 8246,
        }]

        created, updated = self._process(partidos_data)

        self.assertEqual(created, 0)
        self.assertEqual(updated, 1)
        existing_match.refresh_from_db()
        self.assertEqual(self.league.matches.count(), 1)
        # La localía nueva queda absorbida en la fila original y ancla el id federativo
        self.assertEqual(existing_match.home_team_id, self.home_team.id)
        self.assertEqual(existing_match.away_team_id, self.away_team.id)
        self.assertEqual(existing_match.federation_id, '89852')

    def test_withdraws_previous_mirror_duplicate_without_federation_id(self):
        """Escenario real de producción (#485): quedaron dos filas (la antigua sin id y la
        nueva con id). El scrape confirma la que la federación sirve y retira la otra."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        match_date = datetime(2026, 10, 17, 17, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        old_without_id = Match.objects.create(
            league=self.league,
            home_team=self.away_team,
            away_team=self.home_team,
            match_date=match_date,
            federation_id=None,
            status='scheduled',
        )
        current_with_id = Match.objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=match_date,
            federation_id='89852',
            status='scheduled',
        )

        partidos_data = [{
            'ID': 89852,
            'ELOCAL': 'CV SANT JOSEP',
            'EVISITANTE': 'CBM MANACOR',
            'FECHA': '17/10/2026',
            'HORA': '17:00',
            'TORNEO': 8246,
        }]

        created, updated = self._process(partidos_data)

        self.assertEqual(created, 0)
        self.assertEqual(updated, 1)
        current_with_id.refresh_from_db()
        self.assertEqual(current_with_id.status, 'scheduled')
        old_without_id.refresh_from_db()
        self.assertEqual(old_without_id.status, 'withdrawn')
        self.assertEqual(
            Match.objects.filter(status='scheduled', league=self.league).count(), 1
        )

    def test_withdraws_mirror_pair_of_two_rows_without_ids_when_one_is_confirmed(self):
        """Caso de producción del 20/11 y 18/12 (#485): dos filas en espejo sin id en
        ninguna. El scrape llega sin id y en la orientación nueva: confirma la fila que
        se empareja y retira la que quedó de la ejecución anterior."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        match_date = datetime(2026, 11, 20, 23, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        old_row = Match.objects.create(
            league=self.league,
            home_team=self.away_team,
            away_team=self.home_team,
            match_date=match_date,
            status='scheduled',
        )
        new_row = Match.objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=match_date,
            status='scheduled',
        )

        partidos_data = [{
            'ID': '',
            'ELOCAL': 'CV SANT JOSEP',
            'EVISITANTE': 'CBM MANACOR',
            'FECHA': '20/11/2026',
            'HORA': '23:00',
            'TORNEO': 8246,
        }]

        created, updated = self._process(partidos_data)

        self.assertEqual(created, 0)
        self.assertEqual(updated, 1)
        new_row.refresh_from_db()
        self.assertEqual(new_row.status, 'scheduled')
        old_row.refresh_from_db()
        self.assertEqual(old_row.status, 'withdrawn')

    def test_mirror_pair_without_confirmation_is_left_untouched(self):
        """Si el scrape no cubre ese cruce (venga otro partido), no hay confirmación
        y no se retira nada: el barrido es convergente, sin datos no decide."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        match_date = datetime(2026, 11, 20, 23, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        mirror_a = Match.objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=match_date,
            status='scheduled',
        )
        mirror_b = Match.objects.create(
            league=self.league,
            home_team=self.away_team,
            away_team=self.home_team,
            match_date=match_date,
            status='scheduled',
        )

        # El scrape cubre otro cruce distinto (otra fecha), no el espejo
        partidos_data = [{
            'ID': '',
            'ELOCAL': 'CV SANT JOSEP',
            'EVISITANTE': 'CBM MANACOR',
            'FECHA': '27/11/2026',
            'HORA': '18:00',
            'TORNEO': 8246,
        }]

        created, updated = self._process(partidos_data)

        self.assertEqual(created, 1)
        self.assertEqual(updated, 0)
        mirror_a.refresh_from_db()
        mirror_b.refresh_from_db()
        self.assertEqual(mirror_a.status, 'scheduled')
        self.assertEqual(mirror_b.status, 'scheduled')

    def test_ida_vuelta_on_different_dates_is_never_withdrawn(self):
        """La ida y la vuelta comparten cruce pero no fecha: el dedup no puede tocarlas."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        first_leg = Match.objects.create(
            league=self.league,
            home_team=self.home_team,
            away_team=self.away_team,
            match_date=datetime(2026, 10, 17, 17, 0, tzinfo=ZoneInfo('Europe/Madrid')),
            status='scheduled',
        )
        second_leg = Match.objects.create(
            league=self.league,
            home_team=self.away_team,
            away_team=self.home_team,
            match_date=datetime(2026, 11, 20, 17, 0, tzinfo=ZoneInfo('Europe/Madrid')),
            status='scheduled',
        )

        partidos_data = [{
            'ID': '',
            'ELOCAL': 'CV SANT JOSEP',
            'EVISITANTE': 'CBM MANACOR',
            'FECHA': '17/10/2026',
            'HORA': '17:00',
            'TORNEO': 8246,
        }]

        created, updated = self._process(partidos_data)

        self.assertEqual(created, 0)
        self.assertEqual(updated, 1)
        first_leg.refresh_from_db()
        second_leg.refresh_from_db()
        self.assertEqual(first_leg.status, 'scheduled')
        self.assertEqual(second_leg.status, 'scheduled')

    def test_swapped_match_in_progress_or_finished_is_not_claimed(self):
        """Un cruce no jugable (finalizado) no se reclama aunque el par llegue invertido."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        finished = Match.objects.create(
            league=self.league,
            home_team=self.away_team,
            away_team=self.home_team,
            match_date=datetime(2026, 10, 17, 17, 0, tzinfo=ZoneInfo('Europe/Madrid')),
            status='finished',
        )

        partidos_data = [{
            'ID': '',
            'ELOCAL': 'CV SANT JOSEP',
            'EVISITANTE': 'CBM MANACOR',
            'FECHA': '17/10/2026',
            'HORA': '17:00',
            'TORNEO': 8246,
        }]

        created, updated = self._process(partidos_data)

        # El partido finalizado queda intacto y se crea un partido nuevo para el
        # cruce invertido (situación anómala, pero sin reescribir el resultado).
        finished.refresh_from_db()
        self.assertEqual(finished.status, 'finished')
        self.assertEqual(created, 1)
        self.assertEqual(updated, 0)

    def test_html_update_matches_reuses_scheduled_match_with_swapped_home_away(self):
        """La ruta HTML del calendario (update_matches) comparte el emparejamiento en espejo (#485)."""
        from zoneinfo import ZoneInfo
        from datetime import datetime

        old_date = datetime(2026, 10, 17, 0, 0, tzinfo=ZoneInfo('Europe/Madrid'))
        existing_match = Match.objects.create(
            league=self.league,
            home_team=self.away_team,
            away_team=self.home_team,
            match_date=old_date,
            round_number=4,
            status='scheduled',
        )

        match_data = {
            'home_team': 'CV SANT JOSEP',
            'away_team': 'CBM MANACOR',
            'match_date': datetime(2026, 10, 17, 17, 0, tzinfo=ZoneInfo('Europe/Madrid')),
            'round_number': 4,
            'status': 'scheduled',
        }
        self.scraper.update_matches([match_data], {})

        existing_match.refresh_from_db()
        self.assertEqual(Match.all_objects.count(), 1)
        self.assertEqual(existing_match.home_team_id, self.home_team.id)
        self.assertEqual(existing_match.away_team_id, self.away_team.id)
        self.assertEqual(existing_match.status, 'scheduled')


# ---------------------------------------------------------------------------
# Withdrawn team detection: evaluación una sola vez con la unión del scrape (#235)
# ---------------------------------------------------------------------------

class WithdrawnTeamDetectionTests(TestCase):

    def setUp(self):
        from datetime import timedelta
        from ilovevoley.competitions.scraping.federation import FederationScraper

        self.category = Category.objects.create(name='Juvenil')
        self.league = League.objects.create(
            name='Juvenil Masculino',
            federation_id='8246',
            season=Season.objects.resolve('2026-27'),
            competition_type='regular',
            match_format='standard',
            visibility_type='main',
        )
        self.league.categories.add(self.category)
        self.team_a = Team.objects.create(
            name='EQUIPO A', federation_id='g_a', category=self.category, is_active=True
        )
        self.team_b = Team.objects.create(
            name='EQUIPO B', federation_id='g_b', category=self.category, is_active=True
        )
        self.match = Match.objects.create(
            league=self.league,
            home_team=self.team_a,
            away_team=self.team_b,
            match_date=timezone.now() + timedelta(days=3),
            status='scheduled',
        )
        self.scraper = FederationScraper(self.league)

    def test_partial_update_teams_does_not_deactivate_absent_teams(self):
        """Un scrape parcial (una sola jornada/endpoint) no debe retirar al resto de equipos."""
        self.scraper.update_teams([{'name': 'EQUIPO A', 'federation_id': 'g_a'}])

        self.team_b.refresh_from_db()
        self.assertTrue(self.team_b.is_active)

    def test_detect_withdrawn_teams_deactivates_absent_and_withdraws_match(self):
        self.scraper.detect_withdrawn_teams({'g_a'})

        self.team_b.refresh_from_db()
        self.match.refresh_from_db()
        self.assertFalse(self.team_b.is_active)
        self.assertEqual(self.match.status, 'withdrawn')

    def test_detect_withdrawn_teams_keeps_teams_present_in_union(self):
        self.scraper.detect_withdrawn_teams({'g_a', 'g_b'})

        self.team_a.refresh_from_db()
        self.team_b.refresh_from_db()
        self.match.refresh_from_db()
        self.assertTrue(self.team_a.is_active)
        self.assertTrue(self.team_b.is_active)
        self.assertEqual(self.match.status, 'scheduled')

    def test_detect_withdrawn_teams_does_not_deactivate_team_in_season_standings(self):
        """Regla de #660: un equipo presente en la clasificación oficial (Standing) de una liga
        de la temporada actual no debe ser marcado como inactivo por detect_withdrawn_teams aunque
        no aparezca en los federation_ids de un scrape parcial o cruzado."""
        from ilovevoley.competitions.models import Standing

        Standing.objects.create(league=self.league, team=self.team_b, position=2)

        self.scraper.detect_withdrawn_teams({'g_a'})

        self.team_b.refresh_from_db()
        self.assertTrue(self.team_b.is_active)
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, 'scheduled')


# ---------------------------------------------------------------------------
# Identidad de equipos: el id de club federativo manda sobre el nombre (#380)
# ---------------------------------------------------------------------------

class UpdateTeamsFederationClubTests(TestCase):

    def setUp(self):
        from ilovevoley.teams.models import Club
        from ilovevoley.competitions.scraping.federation import FederationScraper

        self.category = Category.objects.create(name='Senior')
        self.league = League.objects.create(
            name='Superliga 2', federation_id='9001', season=Season.objects.resolve('2026-27'),
            competition_type='regular', match_format='standard', visibility_type='main',
        )
        self.league.categories.add(self.category)
        self.mataro = Club.objects.create(federation_id='10', official_name='CV MATARO')
        self.mayurqa = Club.objects.create(federation_id='20', official_name='CLUB MAYURQA')
        self.scraper = FederationScraper(self.league)

    def test_sponsor_rename_keeps_team_in_its_club(self):
        """El equipo renombrado por patrocinador es otra fila, pero el id de club lo sitúa."""
        teams = self.scraper.update_teams([
            {'name': 'PEP MASCARO CMV PORTOL ROJO', 'federation_id': 'g_new', 'federation_club_id': '10'},
        ])

        self.assertEqual(teams['PEP MASCARO CMV PORTOL ROJO'].club, self.mataro)

    def test_name_match_from_other_club_is_not_reused(self):
        """Un nombre coincidente de otro club no se adueña del federation_id."""
        other = Team.objects.create(
            name='CV ATLETICO', federation_id='g_old', category=self.category, club=self.mayurqa,
        )

        teams = self.scraper.update_teams([
            {'name': 'CV ATLETICO', 'federation_id': 'g_new', 'federation_club_id': '10'},
        ])

        other.refresh_from_db()
        self.assertEqual(other.federation_id, 'g_old')
        self.assertNotEqual(teams['CV ATLETICO'].pk, other.pk)
        self.assertEqual(teams['CV ATLETICO'].club, self.mataro)


RESULTS_HTML_464 = """<h3>JORNADA 1</h3><div class='info_partido little'>
 <div class='top'><span class='pabellon'>Pav.</span><span class='municipio'>Palma</span>
  <span class='fecha'>10/10/2026 - 18:00</span></div>
 <div class='datos_partido'><table><tbody><tr>
  <td><div class='bandera'><img src='https://voleibolib.federatio.com//fichas/clubes/100mini.jpg?4029'></div>
   <span class='nombreEquipo'>NATUR VOLEY PALMA MAYURQA</span></td>
  <td><span class='marcador'></span></td>
  <td><div class='bandera'><img src='https://voleibolib.federatio.com//fichas/clubes/131mini.jpg?1'></div>
   <span class='nombreEquipo'>CAS TORD CMV.PÒRTOL ROJO</span></td>
 </tr></tbody></table></div></div>"""


class UpdateMatchesClubFallbackTests(TestCase):
    """El HTML de resultados no trae equipos: si el nombre no casa, desempata el club (#464)."""

    def setUp(self):
        from ilovevoley.teams.models import Club
        from ilovevoley.competitions.scraping.federation import FederationScraper
        from ilovevoley.competitions.scraping.parsers import MatchesParser

        category = Category.objects.create(name='Cadete')
        self.league = League.objects.create(
            name='Cadete Masculino - Grupo C', federation_id='8253', season=Season.objects.resolve('2026-27'),
            competition_type='regular', match_format='standard', visibility_type='main',
        )
        self.league.categories.add(category)
        # Como en producción: el equipo renombrado no tiene club y el club tiene otro equipo en la liga
        self.natur_club = Club.objects.create(federation_id='100', official_name='VOLEY PALMA MAYURQA')
        self.natur = Team.objects.create(
            name='NATUR POKE VOLEY PALMA MAYURQA', federation_id='8253_natur_poke_voley_palma_mayurqa',
            category=category,
        )
        self.black = Team.objects.create(
            name='VOLEY PALMA MAYURQA BLACK', federation_id='8253_voley_palma_mayurqa_black',
            category=category, club=self.natur_club,
        )
        self.portol_club = Club.objects.create(federation_id='131', official_name='CLUB MARRATXI VOLEI PORTOL')
        self.portol = Team.objects.create(
            name='CAS TORD CMV.PORTOL ROJO', federation_id='8253_cas_tord_cmv.portol_rojo', category=category,
        )
        for home, away, round_number in ((self.portol, self.natur, 2), (self.black, self.portol, 3)):
            Match.objects.create(
                league=self.league, home_team=home, away_team=away, round_number=round_number,
                match_date=timezone.now(),
            )
        self.scraper = FederationScraper(self.league)
        self.matches = MatchesParser(self.league).parse_content(RESULTS_HTML_464)['matches']

    def test_sponsor_change_matches_renamed_team_not_other_club_team(self):
        self.scraper.update_matches(self.matches, {})

        self.assertTrue(
            Match.objects.filter(league=self.league, round_number=1, home_team=self.natur, away_team=self.portol).exists()
        )
        self.natur.refresh_from_db()
        self.portol.refresh_from_db()
        self.assertEqual(self.natur.club, self.natur_club)
        self.assertEqual(self.portol.club, self.portol_club)  # encontrado por nombre, sin club previo

    def test_ambiguous_candidates_are_not_guessed(self):
        """Dos equipos de la liga casan con el nombre sin patrocinador: no se elige ninguno."""
        other = Team.objects.create(
            name='NATUR VOLEY PALMA MAYURQA NEGRO', federation_id='8253_natur_negro',
            category=self.natur.category, club=self.natur_club,
        )
        Match.objects.create(
            league=self.league, home_team=other, away_team=self.portol, round_number=3, match_date=timezone.now(),
        )

        self.scraper.update_matches(self.matches, {})

        self.assertFalse(Match.objects.filter(league=self.league, round_number=1).exists())

    def test_category_fallback_without_prior_league_matches(self):
        """Sin partidos previos en la liga, el club + categoría aún desempata (#464 / Sentry)."""
        Match.objects.filter(league=self.league).delete()

        self.scraper.update_matches(self.matches, {})

        self.assertTrue(
            Match.objects.filter(league=self.league, round_number=1, home_team=self.natur, away_team=self.portol).exists()
        )

    def test_find_similar_matches_sponsor_name(self):
        """El PAT federativo a veces llega como nombre del partido, no como Team.name."""
        self.natur.name = 'MAYURQA'
        self.natur.sponsor_name = 'NATUR VOLEY PALMA MAYURQA'
        self.natur.save(update_fields=['name', 'sponsor_name'])

        found = self.scraper._find_similar_team('NATUR VOLEY PALMA MAYURQA')

        self.assertEqual(found, self.natur)


class UpdateMatchesHistoricalMissingTeamTests(TestCase):
    """Liga histórica: un equipo ausente de la clasificación se crea para no perder el partido (#483)."""

    def _scrape(self, *, is_historical):
        from ilovevoley.competitions.scraping.federation import FederationScraper
        category = Category.objects.create(name='Alevín')
        league = League.objects.create(
            name='Alevín 4x4', federation_id='6754', match_format='standard',
            season=Season.objects.resolve('2024-25'), competition_type='regular',
            is_historical=is_historical,
        )
        league.categories.add(category)
        Team.objects.create(name='LOCAL', federation_id='6754_local', category=category)
        FederationScraper(league).update_matches([{
            'home_team': 'LOCAL', 'away_team': 'HIPER CENTRO CV MANACOR',
            'home_score': 3, 'away_score': 0, 'status': 'finished',
            'match_date': timezone.now(), 'round_number': 1,
        }], {})
        return league

    def test_historical_league_creates_missing_team_and_keeps_match(self):
        league = self._scrape(is_historical=True)

        match = Match.all_objects.get(league=league)
        self.assertEqual(match.away_team.name, 'HIPER CENTRO CV MANACOR')
        self.assertTrue(match.away_team.is_active)

    def test_live_league_still_skips_unknown_team(self):
        league = self._scrape(is_historical=False)

        self.assertFalse(Match.all_objects.filter(league=league).exists())


# ---------------------------------------------------------------------------
# Identidad estable entre temporadas (#428)
# ---------------------------------------------------------------------------

class UpdateTeamsIdentityTests(TestCase):
    """Nueva aparición por federation_id; identidad exacta; colores distintos."""

    def setUp(self):
        from ilovevoley.teams.models import Club
        from ilovevoley.competitions.scraping.federation import FederationScraper

        self.category = Category.objects.create(name='Infantil', gender='male')
        self.league = League.objects.create(
            name='Liga', federation_id='id-428', season=Season.objects.resolve('2026-27'),
            competition_type='regular', match_format='standard', visibility_type='main',
        )
        self.league.categories.add(self.category)
        self.club = Club.objects.create(federation_id='10', official_name='CV Portol')
        self.scraper = FederationScraper(self.league)

    def test_new_federation_id_does_not_steal_previous_row(self):
        old = Team.objects.create(
            name='ALARO CLINICA', federation_id='fed-old', club=self.club, category=self.category,
            sponsor_name='CLINICA',
        )
        from ilovevoley.teams.identity import resolve_team_identity
        resolve_team_identity(old, sponsor_name='CLINICA')

        self.scraper.update_teams([
            {
                'name': 'ALARO NIU',
                'federation_id': 'fed-new',
                'federation_club_id': '10',
                'sponsor_name': 'NIU',
            },
        ])
        old.refresh_from_db()
        self.assertEqual(old.federation_id, 'fed-old')
        self.assertEqual(old.name, 'ALARO CLINICA')
        new = Team.objects.get(federation_id='fed-new')
        self.assertNotEqual(new.pk, old.pk)

    def test_portol_colors_do_not_auto_link(self):
        self.scraper.update_teams([
            {'name': 'PORTOL ROJO', 'federation_id': 'r-old', 'federation_club_id': '10'},
            {'name': 'PORTOL NEGRO', 'federation_id': 'n-new', 'federation_club_id': '10'},
        ])
        rojo = Team.objects.get(federation_id='r-old')
        negro = Team.objects.get(federation_id='n-new')
        self.assertIsNotNone(rojo.identity_id)
        self.assertIsNotNone(negro.identity_id)
        self.assertNotEqual(rojo.identity_id, negro.identity_id)

    def test_exact_sponsor_change_shares_identity_and_keeps_display_names(self):
        """El cambio exacto de patrocinador comparte identidad y cada aparición
        conserva el nombre con el que se jugó esa temporada (#428)."""
        self.scraper.update_teams([
            {
                'name': 'ALARO CLINICA DENTAL',
                'federation_id': 'fed-old',
                'federation_club_id': '10',
                'sponsor_name': 'CLINICA DENTAL',
            },
        ])
        old = Team.objects.get(federation_id='fed-old')
        self.scraper.update_teams([
            {
                'name': 'ALARO CONSTRUCCIONES NIU',
                'federation_id': 'fed-new',
                'federation_club_id': '10',
                'sponsor_name': 'CONSTRUCCIONES NIU',
            },
        ])
        new = Team.objects.get(federation_id='fed-new')
        old.refresh_from_db()
        self.assertNotEqual(new.pk, old.pk)
        self.assertIsNotNone(new.identity_id)
        self.assertEqual(old.identity_id, new.identity_id)
        self.assertEqual(old.name, 'ALARO CLINICA DENTAL')
        self.assertEqual(new.name, 'ALARO CONSTRUCCIONES NIU')

    def test_find_or_create_by_name_does_not_reuse_other_color(self):
        """El camino JSON no debe fusionar PORTOL ROJO con NEGRO por similitud (#428)."""
        from ilovevoley.teams.identity import resolve_team_identity

        rojo = Team.objects.create(
            name='PORTOL ROJO', federation_id='r-old', club=self.club, category=self.category,
        )
        resolve_team_identity(rojo)
        negro = self.scraper._find_or_create_team_by_name(
            'PORTOL NEGRO', self.league, self.category, club_fed_id='10',
        )
        rojo.refresh_from_db()
        self.assertNotEqual(negro.pk, rojo.pk)
        self.assertEqual(negro.name, 'PORTOL NEGRO')
        self.assertIsNotNone(negro.identity_id)
        self.assertNotEqual(negro.identity_id, rojo.identity_id)


# ---------------------------------------------------------------------------
# Parciales: validación manual, parseo del .asp y penalización
# ---------------------------------------------------------------------------

from ilovevoley.competitions.scraping.base import (  # noqa: E402
    is_penalty_result,
    parse_set_scores_string,
    validate_set_scores,
)
from ilovevoley.competitions.scraping.parsers import MatchesParser  # noqa: E402


class ValidateSetScoresTests(TestCase):
    """Regla de puntos de los parciales de entrada manual."""

    def test_valid_set_scores(self):
        standard = League(match_format='standard')
        three = League(match_format='tournament_3sets')
        alevin = League(match_format='alevin_balear')
        cases = {
            'empty list': ([], standard),
            'none': (None, standard),
            'best of five with tiebreak': (
                [[25, 20], [20, 25], [25, 22], [20, 25], [15, 12]], standard,
            ),
            'sweep all sets to 25': ([[25, 20], [25, 18], [25, 22]], standard),
            'deuce set': ([[26, 24], [20, 25], [25, 18], [25, 17]], standard),
            # 2-0: no llega al máximo, ningún set es decisivo
            'three-set short match uses 25': ([[25, 20], [25, 18]], three),
            'three-set decider to 15': ([[25, 20], [20, 25], [15, 11]], three),
            'alevin last set to 15': ([[25, 20], [25, 18], [15, 12]], alevin),
        }
        for label, (scores, league) in cases.items():
            with self.subTest(label):
                self.assertTrue(validate_set_scores(scores, league))

    def test_invalid_set_scores(self):
        standard = League(match_format='standard')
        cases = {
            'set without two-point lead': [[25, 24], [25, 20], [25, 20]],
            'deciding set below 15': [[25, 20], [20, 25], [25, 22], [20, 25], [14, 12]],
            'deciding set without two-point lead': [
                [25, 20], [20, 25], [25, 22], [20, 25], [15, 14],
            ],
            # 2 sets repartidos -> 1-1 no es un marcador válido
            'derived score must be valid': [[25, 20], [20, 25]],
        }
        for label, scores in cases.items():
            with self.subTest(label):
                self.assertFalse(validate_set_scores(scores, standard))


class ParseSetScoresStringTests(TestCase):
    def test_returns_none_for_invalid_input(self):
        self.assertIsNone(parse_set_scores_string(''))
        self.assertIsNone(parse_set_scores_string(None))
        self.assertIsNone(parse_set_scores_string('sin datos'))


class PenaltyDetectionTests(TestCase):
    def test_penalty_result_detection(self):
        cases = {
            'all sets to zero (home)': ([[25, 0], [25, 0], [25, 0]], True),
            'all sets to zero (away)': ([[0, 25], [0, 25], [0, 25]], True),
            'normal result': ([[25, 20], [20, 25], [25, 22]], False),
            'mixed zero': ([[25, 0], [25, 20]], False),
        }
        for label, (sets, expected) in cases.items():
            with self.subTest(label):
                self.assertEqual(is_penalty_result(sets), expected)


class MatchesParserSetScoresTests(TestCase):
    """El .asp de resultados publica los parciales en el segundo marcador."""

    def setUp(self):
        self.league = League.objects.create(
            name='Senior', federation_id='p-1', match_format='standard',
            season=Season.objects.resolve('2026-27'), competition_type='regular',
        )
        self.parser = MatchesParser(self.league)

    def _content(self, sets_html):
        return (
            "<h3>JORNADA 1</h3>"
            "<div class='info_partido little' align='center'>"
            "  <div class='top'><span class='municipio'>Palma</span>"
            "    <span class='fecha'>26/09/2026 - 17:00</span></div>"
            "  <div class='datos_partido'>"
            "    <span class='nombreEquipo'>LOCAL</span>"
            "    <span class='marcador'>3 - 0</span>"
            "    <span class='nombreEquipo'>VISITANTE</span>"
            "  </div>"
            "  <div class='estado_partido' id='finalizado'>"
            f"    <span class='marcador'>{sets_html}</span>"
            "  </div>"
            "</div>"
        )

    def test_extracts_set_scores(self):
        data = self.parser.parse_content(self._content('25-10/25-15/25-11'))
        self.assertEqual(data['matches'][0]['set_scores'], [[25, 10], [25, 15], [25, 11]])

    def test_no_sets_span_means_none(self):
        data = self.parser.parse_content(self._content(''))
        self.assertIsNone(data['matches'][0]['set_scores'])

    def test_cleans_question_marks_and_ext_in_venue(self):
        html = (
            "<h3>JORNADA 1</h3>"
            "<div class='info_partido little' align='center'>"
            "  <div class='top'>"
            "    <span class='pabellon'>Pav.?Col.?Sant?Josep?Obrer?EXT</span>"
            "    <span class='municipio'>Palma</span>"
            "    <span class='fecha'>26/09/2026 - 17:00</span>"
            "  </div>"
            "  <div class='datos_partido'>"
            "    <span class='nombreEquipo'>LOCAL</span>"
            "    <span class='marcador'></span>"
            "    <span class='nombreEquipo'>VISITANTE</span>"
            "  </div>"
            "</div>"
        )
        data = self.parser.parse_content(html)
        self.assertEqual(data['matches'][0]['venue'], 'Pav. Col. Sant Josep Obrer EXTERIOR')



class UpdateMatchesSetScoresTests(TestCase):
    """Los parciales del scraping se persisten sin pisar correcciones previas."""

    def setUp(self):
        from ilovevoley.competitions.scraping.federation import FederationScraper
        self.category = Category.objects.create(name='Senior')
        self.league = League.objects.create(
            name='Senior', federation_id='8247', match_format='standard',
            season=Season.objects.resolve('2026-27'), competition_type='regular',
        )
        self.league.categories.add(self.category)
        self.home = Team.objects.create(
            name='LOCAL', federation_id='u_local', category=self.category, is_active=True,
        )
        self.away = Team.objects.create(
            name='VISITANTE', federation_id='u_away', category=self.category, is_active=True,
        )
        self.scraper = FederationScraper(self.league)
        self.match = Match.objects.create(
            league=self.league, home_team=self.home, away_team=self.away,
            match_date=timezone.now(), round_number=1, status='finished',
            home_score=3, away_score=0,
        )

    def _match_data(self, set_scores):
        return {
            'home_team': 'LOCAL', 'away_team': 'VISITANTE',
            'home_score': 3, 'away_score': 0, 'status': 'finished',
            'round_number': 1, 'set_scores': set_scores,
        }

    def test_persists_set_scores_and_marks_penalty(self):
        self.scraper.update_matches([self._match_data([[25, 0], [25, 0], [25, 0]])], {})
        self.match.refresh_from_db()
        self.assertEqual(self.match.set_scores, [[25, 0], [25, 0], [25, 0]])
        self.assertTrue(self.match.result_penalized)

    def test_does_not_overwrite_existing_set_scores(self):
        self.match.set_scores = [[25, 20], [25, 18], [25, 22]]
        self.match.save(update_fields=['set_scores'])

        self.scraper.update_matches([self._match_data([[25, 0], [25, 0], [25, 0]])], {})

        self.match.refresh_from_db()
        self.assertEqual(self.match.set_scores, [[25, 20], [25, 18], [25, 22]])
        self.assertFalse(self.match.result_penalized)


class UpdateMatchesResultPersistenceTests(TestCase):
    """El resultado scrapeado de un partido existente llega a base de datos (#286).

    La ruta de merge busca por jornada un partido programado sin marcador y
    vuelca el resultado final. El detector de cambios no debe adelantar el
    marcador en memoria: si lo hace, el merge no ve campos por actualizar y el
    resultado se pierde aunque el push de aviso salga.
    """

    def setUp(self):
        from ilovevoley.competitions.scraping.federation import FederationScraper
        self.category = Category.objects.create(name='Senior')
        self.league = League.objects.create(
            name='Senior', federation_id='8247', match_format='standard',
            season=Season.objects.resolve('2026-27'), competition_type='regular',
        )
        self.league.categories.add(self.category)
        self.home = Team.objects.create(
            name='LOCAL', federation_id='u_local', category=self.category, is_active=True,
        )
        self.away = Team.objects.create(
            name='VISITANTE', federation_id='u_away', category=self.category, is_active=True,
        )
        self.scraper = FederationScraper(self.league)
        self.match = Match.objects.create(
            league=self.league, home_team=self.home, away_team=self.away,
            match_date=timezone.now(), round_number=1, status='scheduled',
        )

    def _match_data(self):
        return {
            'home_team': 'LOCAL', 'away_team': 'VISITANTE',
            'home_score': 3, 'away_score': 1, 'status': 'finished',
            'round_number': 1, 'set_scores': [[25, 20], [20, 25], [25, 18], [25, 22]],
        }

    @patch('ilovevoley.competitions.scraping.federation.notify_match_result_after_save')
    def test_scraped_result_is_persisted(self, mock_notify_after_save):
        self.scraper.update_matches([self._match_data()], {})

        self.match.refresh_from_db()
        self.assertEqual(self.match.status, 'finished')
        self.assertEqual(self.match.home_score, 3)
        self.assertEqual(self.match.away_score, 1)
        self.assertEqual(self.match.set_scores, [[25, 20], [20, 25], [25, 18], [25, 22]])
        mock_notify_after_save.assert_called_once()
        self.assertFalse(mock_notify_after_save.call_args[0][1])


# ---------------------------------------------------------------------------
# Jornada real en partidos del JSON unificado (#369)
# ---------------------------------------------------------------------------

def _results_html(round_number, home_club, away_club):
    return (
        f"<h3>JORNADA {round_number}</h3><div class='info_partido little'>"
        f"<img src='https://x//fichas/clubes/{home_club}mini.jpg?1'>"
        f"<img src='https://x//fichas/clubes/{away_club}mini.jpg?1'></div>"
    )


class RoundFixtureMixin:
    """Liga 8248 con dos equipos, compartida por los tests de jornada."""

    def setUp(self):
        category = Category.objects.create(name='Senior')
        self.league = League.objects.create(
            name='Liga 8248', federation_id='8248', season=Season.objects.resolve('2025-26'),
            competition_type='league', match_format='standard', visibility_type='main',
        )
        self.league.categories.add(category)
        Team.objects.create(name='Club A', federation_id='a', category=category, is_active=True)
        Team.objects.create(name='Club B', federation_id='b', category=category, is_active=True)


class JSONRoundNumberTests(RoundFixtureMixin, TestCase):
    """El JSON no trae jornada: se cruza con el HTML de resultados por club local/visitante."""

    def _partido(self, fed_id, local, visitante, club_local, club_visitante, fecha):
        return {
            'ID': fed_id, 'ELOCAL': local, 'EVISITANTE': visitante, 'FECHA': fecha, 'HORA': '12:00',
            'ID_CLUB_LOCAL': club_local, 'ID_CLUB_VISITANTE': club_visitante,
            'RESULTADO_LOCAL': None, 'RESULTADO_VISITANTE': None,
        }

    @patch('ilovevoley.competitions.scraping.federation.FederationScraper._fetch_json_with_retry')
    def test_ida_y_vuelta_get_their_own_round_and_existing_match_is_corrected(self, fetch):
        from ilovevoley.competitions.scraping.federation import FederationScraper

        # Sin jor = jornada actual (1); con jor, esa jornada. Fuera de rango el servidor devuelve la 1.
        pages = {'jor=2': _results_html(2, 20, 10)}
        fetch.side_effect = lambda url: MagicMock(
            text=next((v for k, v in pages.items() if k in url), _results_html(1, 10, 20))
        )

        # Partido ya importado antes con la jornada falsa por defecto.
        a, b = Team.objects.get(name='Club A'), Team.objects.get(name='Club B')
        Match.objects.create(
            league=self.league, home_team=a, away_team=b, federation_id='1',
            match_date=timezone.make_aware(timezone.datetime(2026, 10, 11, 12, 0)), round_number=1,
        )
        scraper = FederationScraper(self.league)
        scraper._process_json_matches_unified(
            self.league,
            [
                self._partido('1', 'Club A', 'Club B', 10, 20, '11/10/2026'),
                self._partido('2', 'Club B', 'Club A', 20, 10, '18/10/2026'),
            ],
            'Senior', '8248', '1', round_map=scraper._fetch_round_map(self.league, {('10', '20'), ('20', '10')}),
        )

        self.assertEqual(fetch.call_count, 2)  # jornada actual + la contigua; no recorre la liga entera
        self.assertEqual(Match.objects.get(federation_id='1').round_number, 1)
        self.assertEqual(Match.objects.get(federation_id='2').round_number, 2)

    @patch('ilovevoley.competitions.scraping.federation.FederationScraper._fetch_json_with_retry',
           side_effect=Exception('boom'))
    def test_round_map_failure_does_not_block_import(self, fetch):
        from ilovevoley.competitions.scraping.federation import FederationScraper

        self.assertEqual(FederationScraper(self.league)._fetch_round_map(self.league, {('10', '20')}), {})


class BackfillMatchRoundsCommandTests(RoundFixtureMixin, TestCase):
    """El histórico con jornada falsa 1 se corrige recorriendo la liga entera, y dry-run no guarda."""

    @patch('ilovevoley.competitions.scraping.federation.FederationScraper._fetch_json_with_retry')
    def test_backfill_fixes_vuelta_and_dry_run_changes_nothing(self, fetch):
        from ilovevoley.teams.models import Club

        pages = {'jor=1': _results_html(1, 10, 20), 'jor=2': _results_html(2, 20, 10)}
        # jor=3 fuera de rango: el servidor devuelve la jornada 1, que debe cortar el recorrido.
        fetch.side_effect = lambda url: MagicMock(
            text=next((v for k, v in pages.items() if k in url), _results_html(1, 10, 20))
        )
        club_a = Club.objects.create(federation_id='10')
        club_b = Club.objects.create(federation_id='20')
        a = Team.objects.get(name='Club A')
        b = Team.objects.get(name='Club B')
        a.club, b.club = club_a, club_b
        a.save()
        b.save()
        date = timezone.now()
        Match.objects.create(league=self.league, home_team=a, away_team=b, match_date=date, round_number=1)
        vuelta = Match.objects.create(league=self.league, home_team=b, away_team=a, match_date=date, round_number=1)

        call_command('backfill_match_rounds', '--dry-run', '--delay', '0', stdout=StringIO())
        vuelta.refresh_from_db()
        self.assertEqual(vuelta.round_number, 1)

        call_command('backfill_match_rounds', '--delay', '0', stdout=StringIO())
        vuelta.refresh_from_db()
        self.assertEqual(vuelta.round_number, 2)


class UpdateStandingsFromMatchesTests(TestCase):
    """La tabla federativa agrupa G3 (3-0 y 3-1) y en alevín trae G/P erróneos: el
    desglose sale de los partidos guardados, con lado local/visitante correcto, y un
    equipo sin partidos finalizados conserva lo que dice la federación (#677)."""

    def setUp(self):
        from datetime import timedelta

        self.category = Category.objects.create(name='Juvenil')
        self.league = League.objects.create(
            name='Juvenil Masculino', federation_id='9100',
            season=Season.objects.resolve('2026-27'), competition_type='regular',
            match_format='standard', visibility_type='main',
        )
        self.league.categories.add(self.category)
        self.a, self.b, self.c = (
            Team.objects.create(name=n, federation_id=f'9100_{n}', category=self.category, is_active=True)
            for n in ('A', 'B', 'C')
        )
        when = timezone.now() - timedelta(days=7)
        for home, away, hs, as_ in ((self.a, self.b, 3, 1), (self.b, self.a, 3, 0)):
            Match.objects.create(league=self.league, home_team=home, away_team=away,
                                 home_score=hs, away_score=as_, status='finished', match_date=when)

    def _run(self):
        from ilovevoley.competitions.scraping.federation import FederationScraper

        rows = [{'team_name': t.name, 'position': i, 'played': 2, 'won': 9, 'lost': 9, 'wins_3_0': 7}
                for i, t in enumerate((self.a, self.b, self.c), 1)]
        FederationScraper(self.league).update_standings(rows, {t.name: t for t in (self.a, self.b, self.c)})
        return {s.team_id: s for s in Standing.objects.filter(league=self.league)}

    def test_breakdown_comes_from_matches_on_the_right_side(self):
        standings = self._run()
        a, b, c = standings[self.a.id], standings[self.b.id], standings[self.c.id]
        self.assertEqual((a.wins_3_0, a.wins_3_1, a.losses_0_3, a.losses_1_3), (0, 1, 1, 0))
        self.assertEqual((b.wins_3_0, b.wins_3_1, b.losses_0_3, b.losses_1_3), (1, 0, 0, 1))
        self.assertEqual((c.wins_3_0, c.won), (7, 9))  # sin partidos: dato federativo intacto

    def test_alevin_won_lost_recomputed_from_matches(self):
        self.league.match_format = 'alevin_balear'
        self.league.save()
        standings = self._run()
        self.assertEqual((standings[self.a.id].won, standings[self.a.id].lost), (1, 1))
        self.assertEqual((standings[self.c.id].won, standings[self.c.id].lost), (9, 9))
