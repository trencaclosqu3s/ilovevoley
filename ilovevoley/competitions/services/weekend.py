from datetime import datetime, time, timedelta
from typing import Any

from django.core.cache import cache
from django.db.models import Q, QuerySet
from django.utils import timezone

from ilovevoley.competitions.models import Match
from ilovevoley.content.models import Image
from ilovevoley.core.mixins import get_club_team_filter
from ilovevoley.teams.models import Team

UPCOMING_LIMIT = 12
RESULTS_LIMIT = 6
PHOTOS_LIMIT = 6
# Una foto cuenta como «relevante» para activar la entrada solo si es reciente: si no,
# una única foto histórica de un equipo seguido mantendría la pestaña «Este finde» activa
# para siempre.
RELEVANT_PHOTOS_DAYS = 7
# La navegación consulta el resumen en cada render: se cachea por (usuario, club, día)
# unos minutos para no repetir el cálculo en cada página.
ENTRY_CACHE_TTL = 300
# Sin previa y sin resultados en este margen, «Este finde» pasa a modo fuera de
# temporada: un parón de 10 días en plena liga no cuenta, un verano sí.
OFFSEASON_DAYS = 21
SEASON_SUMMARY_LIMIT = 4
_CACHE_MISSING = object()


def _resolve_local_datetime(dt: datetime | None = None) -> datetime:
    """Asegura que la fecha y hora recibida esté en la zona horaria local activa."""
    if dt is None:
        return timezone.localtime()
    if timezone.is_naive(dt):
        return timezone.make_aware(dt, timezone.get_current_timezone())
    return timezone.localtime(dt)


def _follow_targets(user, organization):
    """Equipos seguidos y categorías de interés del usuario en el club.

    Punto único de la regla de seguimiento (#522): lo comparten el filtro de partidos,
    el filtro de fotos y la comprobación de si hay algo que seguir.
    """
    teams = Team.objects.filter(
        followers__user=user,
        followers__organization=organization,
    ).distinct()
    categories = user.preferred_categories_for(organization)
    return teams, categories


def _match_filter_from_targets(teams, categories, organization) -> Q:
    """Q de partidos para objetivos de seguimiento ya resueltos.

    Regla (idéntica a ``UserMatchesFeed``): los equipos mandan; si no hay equipos, se
    usan las categorías de interés del club más los amistosos del club. Sin ninguna
    de las dos, todos los partidos del club: «Este finde» puede ser la portada y quien
    aún no sigue a nadie ve el finde del club entero.
    """
    if teams.exists():
        return Q(home_team__in=teams) | Q(away_team__in=teams)

    team_filter = get_club_team_filter(organization)
    if categories.exists():
        return (Q(league__categories__in=categories) | Q(is_friendly=True)) & team_filter

    return team_filter


def _valid_follow_context(user, organization) -> bool:
    """¿Hay usuario autenticado y organización con la que resolver preferencias?"""
    return (
        user is not None
        and getattr(user, 'is_authenticated', True)
        and organization is not None
    )


def has_follow_preferences(user, organization) -> bool:
    """Indica si el usuario tiene equipos seguidos o categorías de interés en la organización."""
    if not _valid_follow_context(user, organization):
        return False

    teams, categories = _follow_targets(user, organization)
    return teams.exists() or categories.exists()


def following_match_filter(user, organization) -> Q:
    """Filtro Q de partidos según las preferencias de seguimiento del usuario.

    - Equipos seguidos -> partidos donde juega alguno de ellos (local o visitante).
    - Sin equipos, categorías de interés -> ligas de esas categorías más amistosos del club.
    - Sin preferencias -> partidos de los equipos del club.
    """
    if not _valid_follow_context(user, organization):
        return Q(pk__in=[])

    teams, categories = _follow_targets(user, organization)
    return _match_filter_from_targets(teams, categories, organization)


def weekend_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    """Calcula los límites temporales del fin de semana (viernes 00:00:00 a domingo 23:59:59.999999).

    Zona horaria local de Django (Europe/Madrid).
    - Lunes a jueves: el viernes siguiente.
    - Viernes, sábado y domingo: el fin de semana en curso.
    """
    local_now = _resolve_local_datetime(now)
    weekday = local_now.weekday()  # 0=lunes, ..., 6=domingo

    if weekday in (4, 5, 6):
        friday_date = local_now.date() - timedelta(days=(weekday - 4))
    else:
        friday_date = local_now.date() + timedelta(days=(4 - weekday))

    sunday_date = friday_date + timedelta(days=2)

    tz = timezone.get_current_timezone()
    window_start = timezone.make_aware(datetime.combine(friday_date, time.min), tz)
    window_end = timezone.make_aware(datetime.combine(sunday_date, time.max), tz)

    return window_start, window_end


def weekend_variant(now: datetime | None = None) -> str:
    """Variante temporal de la vista según el día de la semana.

    - 'summary': lunes (resumen del fin de semana cerrado).
    - 'live': viernes, sábado y domingo (fin de semana en juego).
    - 'upcoming': martes, miércoles y jueves (previa del próximo fin de semana).
    """
    local_now = _resolve_local_datetime(now)
    weekday = local_now.weekday()

    if weekday == 0:
        return 'summary'
    if weekday in (4, 5, 6):
        return 'live'
    return 'upcoming'


def _upcoming_matches_queryset(user, organization, now: datetime | None = None) -> QuerySet[Match]:
    """QuerySet base no acotado para próximos partidos programados o en progreso.

    Sin preferencias de seguimiento ``following_match_filter`` cae a los equipos del
    club, así que no hace falta un guardia previo con su propia consulta.
    """
    current_now = _resolve_local_datetime(now)
    start_dt, end_dt = weekend_bounds(current_now)

    base_qs = Match.objects.filter(
        following_match_filter(user, organization),
        status__in=['scheduled', 'in_progress'],
    )

    weekend_qs = base_qs.filter(match_date__gte=start_dt, match_date__lte=end_dt)
    if weekend_qs.exists():
        return weekend_qs

    # Si la ventana del fin de semana no tiene partidos, se amplía a los próximos 7 días
    return base_qs.filter(
        match_date__gte=current_now,
        match_date__lte=current_now + timedelta(days=7),
    )


def upcoming_matches(user, organization, now: datetime | None = None) -> QuerySet[Match]:
    """Próximos partidos relevantes programados o en juego para el usuario y organización.

    Filtra por partidos en la ventana de fin de semana actual o próximo. Si esa ventana
    queda vacía, amplía a los próximos 7 días desde now. Orden ascendente por match_date
    y limitado a 12 partidos.
    """
    qs = _upcoming_matches_queryset(user, organization, now=now)
    return qs.select_related(
        'home_team', 'away_team', 'league'
    ).prefetch_related(
        'league__categories'
    ).distinct().order_by('match_date')[:UPCOMING_LIMIT]


def _recent_results_queryset(user, organization, now: datetime | None = None) -> QuerySet[Match]:
    """QuerySet base no acotado para partidos finalizados en los últimos 7 días."""
    current_now = _resolve_local_datetime(now)
    start_date = current_now - timedelta(days=7)

    return Match.objects.filter(
        following_match_filter(user, organization),
        status='finished',
        match_date__gte=start_date,
        match_date__lte=current_now,
    )


def recent_results(user, organization, now: datetime | None = None) -> QuerySet[Match]:
    """Partidos finalizados de interés del usuario en los últimos 7 días.

    Orden descendente por match_date y limitado a 6 partidos.
    """
    qs = _recent_results_queryset(user, organization, now=now)
    return qs.select_related(
        'home_team', 'away_team', 'league'
    ).prefetch_related(
        'league__categories'
    ).distinct().order_by('-match_date')[:RESULTS_LIMIT]


def _relevant_photos_q(user, organization) -> Q | None:
    """Construye la condición Q para identificar fotos relevantes al seguimiento del usuario.

    Devuelve None si el usuario no tiene preferencias en la organización (evita que un Q vacío
    case con todas las imágenes del club).
    """
    if not _valid_follow_context(user, organization):
        return None

    followed_teams, preferred_categories = _follow_targets(user, organization)
    has_teams = followed_teams.exists()
    has_categories = preferred_categories.exists()

    if not has_teams and not has_categories:
        return None

    rel_q = Q()
    if has_teams:
        rel_q |= Q(match__home_team__in=followed_teams) | Q(match__away_team__in=followed_teams)
    if has_categories:
        rel_q |= Q(categories__in=preferred_categories)

    return rel_q


def recent_photos(user, organization, limit: int = PHOTOS_LIMIT) -> list[Image] | QuerySet[Image]:
    """Fotos recientes aprobadas del club, priorizando las relevantes según seguimiento.

    Primero fotos con partidos de los equipos seguidos o de categorías preferidas,
    y completa con las últimas del club hasta alcanzar el límite.
    """
    # Función pública: un club nulo o un límite no positivo no deben generar una
    # consulta semánticamente errónea (`IS NULL`) ni un slice negativo.
    if organization is None or limit <= 0:
        return []

    base_images = Image.objects.filter(
        organization=organization,
        status='approved',
    )

    rel_q = _relevant_photos_q(user, organization)
    if rel_q is not None:
        relevant_qs = base_images.filter(rel_q).select_related(
            'match', 'uploaded_by'
        ).distinct().order_by('-upload_date')[:limit]
        photos = list(relevant_qs)

        if len(photos) < limit:
            needed = limit - len(photos)
            already_ids = [p.id for p in photos]
            fill_qs = base_images.exclude(id__in=already_ids).select_related(
                'match', 'uploaded_by'
            ).order_by('-upload_date')[:needed]
            photos.extend(list(fill_qs))
        return photos

    return list(
        base_images.select_related('match', 'uploaded_by').distinct().order_by('-upload_date')[:limit]
    )


def _has_relevant_photos(user, organization, now: datetime) -> bool:
    """¿Hay fotos aprobadas **recientes** que casen con el seguimiento del usuario?

    Acotar por fecha evita que una única foto histórica mantenga activa la entrada
    «Este finde» de forma permanente. No cuenta el relleno (fotos del club sin
    relación con el seguimiento).
    """
    rel_q = _relevant_photos_q(user, organization)
    if rel_q is None:
        return False
    return Image.objects.filter(
        organization=organization,
        status='approved',
        upload_date__gte=now - timedelta(days=RELEVANT_PHOTOS_DAYS),
    ).filter(rel_q).exists()


def _entry_version_key(organization_id, user_id) -> str:
    """Contador de versión de las preferencias de seguimiento de un usuario en un club.

    Forma parte de la clave de caché: al incrementarlo, las entradas antiguas dejan de
    usarse sin necesidad de enumerar claves.
    """
    return f'weekend_entry_version:{organization_id}:{user_id}'


def invalidate_weekend_entry_cache(user_id, organization_id) -> None:
    """Invalida el resumen «Este finde» cacheado de un usuario en un club.

    Se llama al cambiar sus equipos/categorías seguidos para que la pestaña y el card
    reflejen el cambio de inmediato, sin esperar al TTL.
    """
    key = _entry_version_key(organization_id, user_id)
    cache.set(key, (cache.get(key) or 0) + 1, None)


def _entry_cache_key(user, organization, now: datetime) -> str:
    version = cache.get(_entry_version_key(organization.pk, user.pk), 0)
    return f'weekend_entry:{organization.pk}:{user.pk}:{version}:{now.date().isoformat()}'


def _prime_entry_cache(user, organization, payload: dict[str, Any], now: datetime) -> None:
    """Deja cacheado el resumen ligero para que la navegación no lo recalcule.

    Si el usuario no tiene preferencias en el club, cachea ``None`` (igual que
    ``weekend_entry``) para que visitar ``/finde/`` en modo club entero no active la
    pestaña ni el card del sidebar fuera de ella.
    """
    if organization is None or user is None or not getattr(user, 'is_authenticated', False):
        return
    cache_key = _entry_cache_key(user, organization, now)
    if not has_follow_preferences(user, organization):
        cache.set(cache_key, None, ENTRY_CACHE_TTL)
        return
    cache.set(
        cache_key,
        {
            'has_content': payload['has_content'],
            'variant': payload['variant'],
            'upcoming_count': payload['upcoming_count'],
        },
        ENTRY_CACHE_TTL,
    )


def _mark_our_side(matches, user, organization, *, followed_ids=None) -> None:
    """Anota en cada partido qué lado es «de los tuyos» y, si terminó, si se ganó.

    ``our_side`` es 'home', 'away' o None: primero un equipo seguido y, si no, un
    equipo del club (FK ``Team.club``). Los equipos casados solo por nombre
    (``club_team_names``, datos históricos sin club) quedan sin lado y sin marca.
    ``outcome`` es 'win', 'loss' o None (sin marcador o sin lado propio).
    """
    if followed_ids is None:
        teams, _categories = _follow_targets(user, organization)
        followed_ids = set(teams.values_list('pk', flat=True))
    club_id = organization.club_id

    def followed(team):
        return team is not None and team.pk in followed_ids

    def from_club(team):
        return team is not None and club_id is not None and team.club_id == club_id

    for match in matches:
        # En un derbi del club manda el equipo seguido, no el lado local.
        if followed(match.home_team):
            match.our_side = 'home'
        elif followed(match.away_team):
            match.our_side = 'away'
        elif from_club(match.home_team):
            match.our_side = 'home'
        elif from_club(match.away_team):
            match.our_side = 'away'
        else:
            match.our_side = None

        match.outcome = None
        if match.our_side and match.home_score is not None and match.away_score is not None:
            ours, theirs = (
                (match.home_score, match.away_score) if match.our_side == 'home'
                else (match.away_score, match.home_score)
            )
            if ours != theirs:
                match.outcome = 'win' if ours > theirs else 'loss'


def _has_results_since(user, organization, now: datetime, days: int) -> bool:
    return Match.objects.filter(
        following_match_filter(user, organization),
        status='finished',
        match_date__gte=now - timedelta(days=days),
        match_date__lte=now,
    ).exists()


def _offseason_overview(user, organization, now: datetime) -> dict[str, Any]:
    """Bloques de la portada fuera de temporada (variante 'offseason').

    - ``next_match``: primer partido programado de los tuyos, sin límite de fecha
      («Vuelve el…»); None si la temporada nueva aún no tiene calendario.
    - ``season`` y ``season_rows``: balance V-D por equipo propio en la última
      temporada con partidos terminados de los tuyos.
    - ``wrappeds``: por cada ficha vinculada (tú o tus hijos/as), ``{person, wrappeds}``
      con sus Wrapped de esa temporada, uno por modalidad.
    - ``last_match`` y ``last_match_photos``: fotos aprobadas del último partido jugado.
    """
    from ilovevoley.rosters.models import Person, PlayerRole, SeasonWrapped

    follow_q = following_match_filter(user, organization)
    next_match = Match.objects.filter(
        follow_q, status='scheduled', match_date__gte=now,
    ).select_related('home_team', 'away_team', 'league').prefetch_related(
        'league__categories'
    ).order_by('match_date').first()

    finished = Match.objects.filter(
        follow_q, status='finished', match_date__lte=now,
    ).distinct()
    last_match = finished.select_related(
        'home_team', 'away_team', 'league__season'
    ).order_by('-match_date').first()

    season = last_match.league.season if last_match and last_match.league_id else None
    featured = [match for match in (next_match, last_match) if match is not None]
    followed_ids = None
    if season is not None or featured:
        teams, _categories = _follow_targets(user, organization)
        followed_ids = set(teams.values_list('pk', flat=True))

    season_rows = []
    if season is not None:
        club_id = organization.club_id

        def counts_for_balance(team):
            if team is None:
                return False
            if followed_ids:
                return team.pk in followed_ids
            return club_id is not None and team.club_id == club_id

        season_matches = list(
            finished.filter(league__season=season).select_related('home_team', 'away_team')
        )
        by_team = {}
        for match in season_matches:
            sides = (
                (match.home_team, match.home_score, match.away_score),
                (match.away_team, match.away_score, match.home_score),
            )
            for team, ours, theirs in sides:
                if not counts_for_balance(team):
                    continue
                row = by_team.setdefault(team.pk, {'team': team, 'wins': 0, 'losses': 0})
                if ours is not None and theirs is not None and ours != theirs:
                    if ours > theirs:
                        row['wins'] += 1
                    else:
                        row['losses'] += 1
        season_rows = sorted(
            by_team.values(), key=lambda r: (-(r['wins'] + r['losses']), r['team'].name)
        )[:SEASON_SUMMARY_LIMIT]

    wrappeds = []
    if season is not None:
        tenant_roles = PlayerRole.objects.for_tenant(organization).filter(season=season)
        people = Person.objects.filter(
            Q(user=user) | Q(parents=user),
            player_roles__in=tenant_roles,
        ).distinct()
        # Agrupado por persona: el cromo es uno por ficha y el Wrapped uno por modalidad.
        for wrapped in (
            SeasonWrapped.objects.filter(person__in=people, season=season)
            .select_related('person').order_by('person__first_name', 'person_id', 'modality')
        ):
            if not wrappeds or wrappeds[-1]['person'].pk != wrapped.person_id:
                wrappeds.append({'person': wrapped.person, 'wrappeds': []})
            wrappeds[-1]['wrappeds'].append(wrapped)

    last_match_photos = []
    if last_match is not None:
        last_match_photos = list(
            Image.objects.filter(organization=organization, status='approved', match=last_match)
            .order_by('-upload_date')[:PHOTOS_LIMIT]
        )
    if featured:
        _mark_our_side(featured, user, organization, followed_ids=followed_ids)

    return {
        'next_match': next_match,
        'season': season,
        'season_rows': season_rows,
        'wrappeds': wrappeds,
        'last_match': last_match,
        'last_match_photos': last_match_photos,
    }


def _attach_live_state(matches) -> None:
    """Marcador del marcador de grada (#578) en ``match.live_state`` si está visible.

    Es la misma caché que lee la ficha del partido; la portada no se refresca sola,
    así que muestra el marcador del momento en que se abrió.
    """
    from ilovevoley.competitions.scoreboard_api import live_state_key

    live = [match for match in matches if match.is_live_window]
    states = cache.get_many([live_state_key(match.pk) for match in live]) if live else {}
    for match in matches:
        state = states.get(live_state_key(match.pk))
        match.live_state = state if state and state.get('visible') else None


def weekend_overview(user, organization, now: datetime | None = None) -> dict[str, Any]:
    """Vista agregada completa de la pantalla «Este finde».

    Devuelve un diccionario con exactamente las claves:
    variant, has_content, upcoming_count, offseason, upcoming, results, photos,
    window_start, window_end, window_expanded.

    Sin previa ni resultados en ``OFFSEASON_DAYS`` la variante es 'offseason' y
    ``offseason`` trae sus bloques (ver ``_offseason_overview``); si no, es None.

    ``window_expanded`` indica que el finde no tenía partidos y ``upcoming`` viene
    de los próximos 7 días, para que la plantilla no lo rotule como «este finde».
    """
    current_now = _resolve_local_datetime(now)
    window_start, window_end = weekend_bounds(current_now)

    upcoming = list(upcoming_matches(user, organization, now=current_now))
    results = list(recent_results(user, organization, now=current_now))
    photos = recent_photos(user, organization, limit=PHOTOS_LIMIT)
    _mark_our_side(upcoming + results, user, organization)
    _attach_live_state(upcoming)

    # El relleno de fotos no cuenta para has_content; solo las relevantes y recientes.
    has_content = bool(
        upcoming or results or _has_relevant_photos(user, organization, current_now)
    )
    upcoming_count = len(upcoming)
    window_expanded = any(
        not (window_start <= match.match_date <= window_end) for match in upcoming
    )

    variant = weekend_variant(current_now)
    if variant == 'summary' and not results:
        # Si es lunes pero no hay resultados del finde que resumir, degradamos a 'upcoming'
        # para mostrar la previa del fin de semana entrante (o su estado vacío).
        variant = 'upcoming'

    offseason = None
    if not upcoming and not _has_results_since(user, organization, current_now, OFFSEASON_DAYS):
        offseason = _offseason_overview(user, organization, current_now)
        variant = 'offseason'
        # Misma regla que ``weekend_entry``: hay portada si los tuyos ya jugaron o
        # tienen partido programado.
        has_content = bool(offseason['next_match'] or offseason['last_match'])

    payload = {
        'variant': variant,
        'has_content': has_content,
        'upcoming_count': upcoming_count,
        'offseason': offseason,
        'upcoming': upcoming,
        'results': results,
        'photos': photos,
        'window_start': window_start,
        'window_end': window_end,
        'window_expanded': window_expanded,
    }
    _prime_entry_cache(user, organization, payload, current_now)
    return payload


def weekend_entry(user, organization, now: datetime | None = None) -> dict[str, Any] | None:
    """Versión ligera para la barra de navegación y el card del sidebar.

    - None si el usuario no tiene preferencias de seguimiento en el club.
    - Dict {'has_content': bool, 'variant': str, 'upcoming_count': int}, cacheado
      por (usuario, club, día) para no repetir consultas en cada render.
    """
    if user is None or not getattr(user, 'is_authenticated', False) or organization is None:
        return None

    current_now = _resolve_local_datetime(now)
    cache_key = _entry_cache_key(user, organization, current_now)
    cached = cache.get(cache_key, _CACHE_MISSING)
    if cached is not _CACHE_MISSING:
        return cached

    if not has_follow_preferences(user, organization):
        # El negativo también se cachea: cualquier cambio de preferencias incrementa la
        # versión de la clave (ver ``invalidate_weekend_entry_cache``), así que no queda
        # obsoleto.
        cache.set(cache_key, None, ENTRY_CACHE_TTL)
        return None

    upcoming_count = min(
        _upcoming_matches_queryset(user, organization, now=current_now).distinct().count(),
        UPCOMING_LIMIT,
    )
    has_results = _recent_results_queryset(user, organization, now=current_now).exists()

    variant = weekend_variant(current_now)
    if variant == 'summary' and not has_results:
        # En lunes sin resultados, degradamos a previa
        variant = 'upcoming'

    has_content = bool(
        upcoming_count or has_results or _has_relevant_photos(user, organization, current_now)
    )
    if not upcoming_count and not _has_results_since(user, organization, current_now, OFFSEASON_DAYS):
        # Fuera de temporada la portada resume la última temporada: hay contenido si
        # los tuyos han jugado alguna vez o ya tienen partido programado.
        variant = 'offseason'
        has_content = Match.objects.filter(
            following_match_filter(user, organization),
            Q(status='finished', match_date__lte=current_now)
            | Q(status='scheduled', match_date__gte=current_now),
        ).exists()

    payload = {
        'has_content': has_content,
        'variant': variant,
        'upcoming_count': upcoming_count,
    }
    cache.set(cache_key, payload, ENTRY_CACHE_TTL)
    return payload
