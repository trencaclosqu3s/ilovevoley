# ilovevoley/competitions/tests/test_portal.py
import json
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ilovevoley.competitions.models import League, Match, Standing
from ilovevoley.competitions.services.public_portal import (
    public_leagues,
    sports_event_jsonld,
)
from ilovevoley.content.models import Video
from ilovevoley.core.models import Organization, Season
from ilovevoley.teams.models import Club, Team


@override_settings(
    ALLOWED_HOSTS=['ilovevoley.es', 'testclub.ilovevoley.es', 'localhost'],
    TENANT_BASE_DOMAIN='ilovevoley.es',
    SECURE_SSL_REDIRECT=False,
)
class PublicLeaguesCatalogTest(TestCase):
    """Catálogo del portal: temporada + visibilidad (regla de producto #124)."""

    def setUp(self):
        self.current = Season.objects.create(
            name='2026-27', start_year=2026, end_year=2027, is_current=True,
        )
        self.past = Season.objects.create(
            name='2025-26', start_year=2025, end_year=2026, is_current=False,
        )
        self.main = League.objects.create(
            name='Liga Main', federation_id='PORTAL-MAIN',
            season=self.current, visibility_type='main',
            is_our_team_related=False, is_active=True,
        )
        self.historical = League.objects.create(
            name='Liga Hist', federation_id='PORTAL-HIST',
            season=self.past, visibility_type='historical',
            is_historical=True, is_active=False, is_our_team_related=False,
        )
        self.reference = League.objects.create(
            name='Liga Ref', federation_id='PORTAL-REF',
            season=self.current, visibility_type='reference',
            is_our_team_related=True, is_active=True,
        )
        self.external = League.objects.create(
            name='Liga Ext', federation_id='PORTAL-EXT',
            season=self.current, visibility_type='external',
            is_our_team_related=False, is_active=True,
        )
        self.friendly = League.objects.create(
            name='Amistosos', federation_id='PORTAL-FRI',
            season=self.current, visibility_type='main',
            competition_type='friendly', is_active=True,
        )

    def test_public_leagues_includes_main_and_historical_for_season(self):
        qs = public_leagues(self.past)
        self.assertIn(self.historical, qs)
        self.assertNotIn(self.main, qs)

    def test_public_leagues_excludes_reference_external_and_friendly(self):
        qs = public_leagues(self.current)
        self.assertIn(self.main, qs)
        self.assertNotIn(self.reference, qs)
        self.assertNotIn(self.external, qs)
        self.assertNotIn(self.friendly, qs)


@override_settings(
    ALLOWED_HOSTS=['ilovevoley.es', 'testclub.ilovevoley.es', 'localhost'],
    TENANT_BASE_DOMAIN='ilovevoley.es',
    SECURE_SSL_REDIRECT=False,
)
class BrandPortalHostTest(TestCase):
    """Portal solo en dominio raíz; en tenant 404 (#124)."""

    def setUp(self):
        self.season = Season.objects.create(
            name='2026-27', start_year=2026, end_year=2027, is_current=True,
        )
        self.past = Season.objects.create(
            name='2025-26', start_year=2025, end_year=2026, is_current=False,
        )
        League.objects.create(
            name='Liga Main', federation_id='PORTAL-HOST-MAIN',
            season=self.season, visibility_type='main', is_active=True,
        )
        League.objects.create(
            name='Liga Pasada', federation_id='PORTAL-HOST-PAST',
            season=self.past, visibility_type='historical', is_active=False,
        )
        club = Club.objects.create(
            official_name='Club Portal Test', federation_id='CLUB-PORTAL',
        )
        Organization.objects.create(
            slug='testclub', name='Test Club Org', club=club, is_active=True,
        )

    def test_anonymous_root_lists_leagues(self):
        listing = self.client.get(
            reverse('portal:league_list'), HTTP_HOST='ilovevoley.es',
        )
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, 'Liga Main')
        self.assertNotContains(listing, 'Liga Pasada')

        index = self.client.get(reverse('portal:index'), HTTP_HOST='ilovevoley.es')
        self.assertEqual(index.status_code, 200)
        self.assertContains(index, 'Liga Main')

    def test_season_param_selects_other_season(self):
        response = self.client.get(
            reverse('portal:league_list'), {'season': self.past.pk},
            HTTP_HOST='ilovevoley.es',
        )
        self.assertContains(response, 'Liga Pasada')
        self.assertNotContains(response, 'Liga Main')

    def test_canonical_points_to_brand_url_without_query_string(self):
        response = self.client.get(
            reverse('portal:index') + '?season=1', HTTP_HOST='ilovevoley.es',
        )
        self.assertContains(
            response, '<link rel="canonical" href="https://ilovevoley.es/competicion/">',
        )
        self.assertContains(
            response, '<meta property="og:url" content="https://ilovevoley.es/competicion/">',
        )

    def test_tenant_host_returns_404(self):
        for name in ('portal:index', 'portal:league_list'):
            with self.subTest(view=name):
                response = self.client.get(
                    reverse(name), HTTP_HOST='testclub.ilovevoley.es',
                )
                self.assertEqual(response.status_code, 404)


@override_settings(
    ALLOWED_HOSTS=['ilovevoley.es', 'testclub.ilovevoley.es', 'localhost'],
    TENANT_BASE_DOMAIN='ilovevoley.es',
    SECURE_SSL_REDIRECT=False,
)
class BrandPortalLeagueViewsTest(TestCase):
    """Detalle, calendario, resultados y clasificación del portal (#124)."""

    def setUp(self):
        self.season = Season.objects.create(
            name='2026-27', start_year=2026, end_year=2027, is_current=True,
        )
        club = Club.objects.create(official_name='Club X', federation_id='CLUB-X')
        self.alpha = Team.objects.create(name='Alpha VC', federation_id='t-alpha', club=club)
        self.beta = Team.objects.create(name='Beta VC', federation_id='t-beta', club=club)
        self.league = League.objects.create(
            name='Liga Main', federation_id='PL-MAIN', season=self.season,
            visibility_type='main', is_active=True,
        )
        self.other = League.objects.create(
            name='Liga Otra', federation_id='PL-OTHER', season=self.season,
            visibility_type='main', is_active=True,
        )
        self.reference = League.objects.create(
            name='Liga Ref', federation_id='PL-REF', season=self.season,
            visibility_type='reference', is_active=True,
        )
        now = timezone.now()
        self.future = Match.objects.create(
            league=self.league, home_team=self.alpha, away_team=self.beta,
            match_date=now + timedelta(days=3), status='scheduled',
            federation_id='PM-FUT',
        )
        self.done = Match.objects.create(
            league=self.league, home_team=self.beta, away_team=self.alpha,
            match_date=now - timedelta(days=3), status='finished',
            home_score=3, away_score=1, federation_id='PM-DONE',
        )
        self.other_future = Match.objects.create(
            league=self.other, home_team=self.alpha, away_team=self.beta,
            match_date=now + timedelta(days=5), status='scheduled',
            federation_id='PM-OTHER',
        )
        Standing.objects.create(
            league=self.league, team=self.alpha, position=2, total_points=3,
        )
        Standing.objects.create(
            league=self.league, team=self.beta, position=1, total_points=10,
        )

    def get(self, name, *args, **params):
        return self.client.get(
            reverse(name, args=args), params, HTTP_HOST='ilovevoley.es',
        )

    def test_league_detail_shows_standings_and_matches(self):
        response = self.get('portal:league_detail', self.league.pk)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Liga Main')
        self.assertContains(response, 'Alpha VC')
        self.assertEqual(
            [s.team for s in response.context['standings']], [self.beta, self.alpha],
        )
        self.assertEqual(list(response.context['upcoming']), [self.future])
        self.assertEqual(list(response.context['recent']), [self.done])

    def test_league_detail_queries_do_not_grow_with_standings(self):
        """La tabla pinta display_logo (club del equipo): sin N+1, como #548 y #588."""
        from django.core.cache import cache
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def count():
            cache.clear()
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.get('portal:league_detail', self.league.pk).status_code, 200)
            return len(ctx)

        count()  # calienta cachés del proceso
        baseline = count()
        for i in range(3):
            club = Club.objects.create(official_name=f'Club E{i}', federation_id=f'CLUB-E{i}')
            team = Team.objects.create(name=f'Extra {i}', federation_id=f't-extra-{i}', club=club)
            Standing.objects.create(league=self.league, team=team, position=i + 3, total_points=1)
        self.assertEqual(count(), baseline)

    def test_league_detail_hides_non_public_league(self):
        response = self.get('portal:league_detail', self.reference.pk)
        self.assertEqual(response.status_code, 404)

    def test_league_detail_of_past_season_opens_without_season_param(self):
        past = Season.objects.create(
            name='2025-26', start_year=2025, end_year=2026, is_current=False,
        )
        old = League.objects.create(
            name='Liga Hist', federation_id='PL-HIST', season=past,
            visibility_type='historical', is_active=False,
        )
        response = self.get('portal:league_detail', old.pk)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Liga Hist')

    def test_calendar_lists_only_upcoming_and_filters_by_league(self):
        response = self.get('portal:calendar')
        self.assertEqual(
            set(response.context['matches']), {self.future, self.other_future},
        )
        response = self.get('portal:calendar', league=self.other.pk)
        self.assertEqual(list(response.context['matches']), [self.other_future])

    def test_in_progress_past_kickoff_stays_on_calendar_and_upcoming(self):
        # Caso límite detectado en pre-push: in_progress con match_date pasado
        # desaparecía del calendario y de «próximos» (tampoco es finished).
        live = Match.objects.create(
            league=self.league, home_team=self.alpha, away_team=self.beta,
            match_date=timezone.now() - timedelta(hours=1), status='in_progress',
            federation_id='PM-LIVE',
        )
        calendar = self.get('portal:calendar')
        self.assertIn(live, calendar.context['matches'])
        detail = self.get('portal:league_detail', self.league.pk)
        self.assertIn(live, detail.context['upcoming'])

    def test_unicode_digit_league_query_does_not_500(self):
        # str.isdigit() acepta '²'; el ORM rompía con ValueError → 500 en URL pública.
        response = self.get('portal:calendar', league='²')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.context['matches']), {self.future, self.other_future},
        )
        response = self.get('portal:standings', league='²')
        self.assertEqual(response.status_code, 404)

    def test_results_lists_only_finished(self):
        response = self.get('portal:results')
        self.assertEqual(list(response.context['matches']), [self.done])
        self.assertContains(response, '3 - 1')

    def test_standings_requires_league_selection(self):
        response = self.get('portal:standings')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['standings']), 0)
        response = self.get('portal:standings', league=self.league.pk)
        self.assertEqual(response.context['selected_league'], self.league)
        self.assertEqual(len(response.context['standings']), 2)

    def test_standings_rejects_league_outside_catalog(self):
        response = self.get('portal:standings', league=self.reference.pk)
        self.assertEqual(response.status_code, 404)

    def test_listing_pages_emit_sports_organization_jsonld_without_people(self):
        # Spec §5: índice y listados llevan SportsOrganization (SEO), nunca datos de personas.
        for name, args in (
            ('portal:index', ()),
            ('portal:league_list', ()),
            ('portal:league_detail', (self.league.pk,)),
            ('portal:calendar', ()),
            ('portal:results', ()),
            ('portal:standings', ()),
        ):
            with self.subTest(view=name):
                response = self.get(name, *args)
                match = re.search(
                    r'<script type="application/ld\+json"[^>]*>(.*?)</script>',
                    response.content.decode(), re.S,
                )
                self.assertIsNotNone(match)
                data = json.loads(match.group(1))
                self.assertEqual(data['@type'], 'SportsOrganization')
                self.assertNotIn('Person', str(data))

    def test_tenant_host_returns_404(self):
        for name, args in (
            ('portal:league_detail', (self.league.pk,)),
            ('portal:calendar', ()),
            ('portal:results', ()),
            ('portal:standings', ()),
        ):
            with self.subTest(view=name):
                response = self.client.get(
                    reverse(name, args=args), HTTP_HOST='testclub.ilovevoley.es',
                )
                self.assertEqual(response.status_code, 404)


@override_settings(
    ALLOWED_HOSTS=['ilovevoley.es', 'testclub.ilovevoley.es', 'localhost'],
    TENANT_BASE_DOMAIN='ilovevoley.es',
    SECURE_SSL_REDIRECT=False,
)
class PortalMatchPrivacyAndJsonLdTest(TestCase):
    """Detalle público: federación sí, media/acta de personas no; SportsEvent sí."""

    def setUp(self):
        user = get_user_model().objects.create_user('u', 'u@example.com', 'x')
        self.season = Season.objects.create(
            name='2026-27', start_year=2026, end_year=2027, is_current=True,
        )
        self.league = League.objects.create(
            name='Liga', federation_id='PORTAL-M-1',
            season=self.season, visibility_type='main', is_active=True,
        )
        home = Team.objects.create(name='Local FC', federation_id='PT-LOC')
        away = Team.objects.create(name='Visitante FC', federation_id='PT-VIS')
        self.match = Match.objects.create(
            league=self.league, home_team=home, away_team=away,
            match_date=timezone.now(), status='finished',
            home_score=3, away_score=1,
            set_scores=[[25, 20], [25, 22], [20, 25], ['<b>x</b>', 1]],
            federation_id='PORTAL-MATCH-1',
            stream_url='https://stream.example/secret',
            acta_data={'home': {'players': [{'name': 'Jugador Secreto'}]}},
        )
        Video.objects.create(
            title='VIDEO_PRIVADO_XYZ', youtube_url='https://youtu.be/dQw4w9WgXcQ',
            created_by=user, match=self.match, season=self.season,
        )
        ref_league = League.objects.create(
            name='Ref', federation_id='PORTAL-M-REF',
            season=self.season, visibility_type='reference', is_active=True,
        )
        self.hidden_match = Match.objects.create(
            league=ref_league, home_team=home, away_team=away,
            match_date=timezone.now(), status='finished',
            federation_id='PORTAL-MATCH-HID',
        )

    def get(self, match, host='ilovevoley.es'):
        return self.client.get(
            reverse('portal:match_detail', args=[match.id]), HTTP_HOST=host,
        )

    def test_match_detail_hides_media_stream_and_lineup_names(self):
        response = self.get(self.match)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Local FC')
        self.assertContains(response, '25-20')
        body = response.content.decode()
        self.assertNotIn('VIDEO_PRIVADO_XYZ', body)
        self.assertNotIn('stream.example', body)
        self.assertNotIn('Jugador Secreto', body)
        # El detalle emite solo SportsEvent, sin duplicar la organización.
        self.assertEqual(body.count('application/ld+json'), 1)
        self.assertIn('"@type": "SportsEvent"', body)
        # Parciales no numéricos se descartan, no se renderizan.
        self.assertNotIn('<b>x</b>', body)

    def test_match_outside_catalog_or_on_tenant_host_is_404(self):
        self.assertEqual(self.get(self.hidden_match).status_code, 404)
        self.assertEqual(self.get(self.match, 'testclub.ilovevoley.es').status_code, 404)

    def test_withdrawn_match_is_gone_only_in_public_league(self):
        # Evita que los partidos retirados ya indexados den 404 y los buscadores los
        # reintenten a diario, sin delatar partidos de ligas fuera del portal.
        Match.all_objects.filter(pk__in=[self.match.pk, self.hidden_match.pk]).update(status='withdrawn')
        self.assertEqual(self.get(self.match).status_code, 410)
        self.assertEqual(self.get(self.hidden_match).status_code, 404)

    def test_sports_event_jsonld_shape(self):
        data = sports_event_jsonld(self.match, 'https://ilovevoley.es/competicion/partidos/1/')
        self.assertEqual(data['@type'], 'SportsEvent')
        self.assertEqual(data['homeTeam']['name'], 'Local FC')
        self.assertEqual(data['awayTeam']['name'], 'Visitante FC')
        self.assertEqual(data['description'], '3-1')
        self.assertNotIn('Jugador Secreto', str(data))
