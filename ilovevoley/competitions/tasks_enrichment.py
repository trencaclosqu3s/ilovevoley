"""Tareas de enriquecimiento y scraping mediante endpoints JSON."""

import logging

from celery import shared_task

from ilovevoley.core.email_utils import send_technical_alert
from ilovevoley.competitions.models import League
from ilovevoley.teams.models import Club, Team
from ilovevoley.competitions.scraping.federation import FederationScraper
from ilovevoley.competitions.tasks_scraping import (
    build_scrape_all_leagues_workflow,
)

logger = logging.getLogger(__name__)

def _run_unified_json():
    """Corre una vez el flujo JSON unificado: resultados (op=0) y próximos (op=1).

    El JSON trae todas las ligas de la BD, así que no hay nada que repartir por liga.
    """
    return {
        'results': scrape_json_results_task(),
        'upcoming': scrape_json_upcoming_task(),
    }


@shared_task(name='enrich_matches_json', bind=True)
def enrich_matches_json_task(self, league_id=None, delay=1.0):
    """Nombre de la PeriodicTask ``enrich-matches``: delega en el flujo JSON unificado.

    ``league_id`` y ``delay`` se aceptan por compatibilidad y no tienen efecto.
    """
    return _run_unified_json()


@shared_task(name='enrich_single_league_json', bind=True)
def enrich_single_league_json_task(self, league_id, delay=1.0):
    """Igual que ``enrich_matches_json``; se conserva el nombre para lanzarla a mano."""
    return _run_unified_json()


@shared_task(name='enrich_upcoming_matches', bind=True)
def enrich_upcoming_matches_task(self, delay=1.0):
    """Igual que ``scrape_json_upcoming``; se conserva el nombre para lanzarla a mano."""
    return scrape_json_upcoming_task()


@shared_task(name='scrape_and_enrich_all', bind=True)
def scrape_and_enrich_all_task(self, round_number=None, category_filter=None, delay=2.0):
    """
    Lanza el scraping de todas las ligas y, al terminar el último, el enriquecimiento JSON.

    Args:
        round_number: Jornada específica (opcional)
        category_filter: Filtrar solo ligas de una categoría específica (opcional)
        delay: Segundos entre el arranque de cada liga y entre operaciones (default: 2.0)

    Returns:
        dict: Ligas encoladas; el resumen del scraping y el del enriquecimiento
        los registran sus propias tareas.
    """
    logger.info("Iniciando scraping completo + enriquecimiento JSON")
    workflow, queued = build_scrape_all_leagues_workflow(
        round_number, category_filter, delay, then=enrich_matches_json_task.si(delay=delay)
    )
    if not workflow:
        # Sin ligas no hay scraping, pero el enriquecimiento sigue su curso como antes.
        enrich_matches_json_task.delay(delay=delay)
        return {'status': 'partial_success', 'leagues_queued': 0}
    return {'status': 'queued', 'leagues_queued': queued}


@shared_task(name='scrape_json_results', bind=True)
def scrape_json_results_task(self, league_id=None, category_filter=None):
    """
    Ejecuta scraping de resultados usando el endpoint JSON op=0 (op=2 dejó de ser válido, #463).
    Usa el nuevo sistema unificado para máxima eficiencia.
    
    Args:
        league_id: ID de la liga específica a procesar (opcional)
        category_filter: Filtrar solo ligas de una categoría específica (opcional)
    
    Returns:
        dict: Estadísticas del scraping realizado
    """
    # Usar la tarea genérica para procesar resultados
    json_url = "https://www.voleibolib.net/JSON/get_partidos_desglose_competiciones.asp?op=0&fini=&ffin="
    
    return process_json_unified_task(
        json_url=json_url,
        op_type='2',
        league_id=league_id,
        category_filter=category_filter,
    )


@shared_task(name='scrape_json_upcoming', bind=True)
def scrape_json_upcoming_task(self, league_id=None, category_filter=None):
    """
    Ejecuta scraping de partidos próximos usando el endpoint JSON op=1.
    Usa el nuevo sistema unificado para máxima eficiencia.
    
    Args:
        league_id: ID de la liga específica a procesar (opcional)
        category_filter: Filtrar solo ligas de una categoría específica (opcional)
    
    Returns:
        dict: Estadísticas del scraping realizado
    """
    # Usar la tarea genérica para procesar partidos próximos
    json_url = "https://www.voleibolib.net/JSON/get_partidos_desglose_competiciones.asp?op=1&fini=&ffin="
    
    return process_json_unified_task(
        json_url=json_url,
        op_type='1',
        league_id=league_id,
        category_filter=category_filter,
    )


@shared_task(name='process_json_unified', bind=True)
def process_json_unified_task(self, json_url, op_type='1', league_id=None, category_filter=None):
    """
    Tarea genérica para procesar cualquier endpoint JSON de forma unificada.
    
    Args:
        json_url: URL del endpoint JSON
        op_type: Tipo de operación ('1' para próximos, '2' para resultados, etc.)
        league_id: ID de la liga específica a procesar (opcional)
        category_filter: Filtrar solo ligas de una categoría específica (opcional)
    
    Returns:
        dict: Estadísticas del procesamiento realizado
    """
    logger.info(f"Iniciando procesamiento JSON unificado (op={op_type}) desde: {json_url}")
    
    try:
        # Obtener ligas activas para validación
        leagues = League.objects.filter(is_active=True).prefetch_related('categories')
        
        # Filtrar por liga específica si se especifica
        if league_id:
            leagues = leagues.filter(id=league_id)
        
        # Filtrar por categoría si se especifica
        if category_filter:
            leagues = leagues.filter(categories__name__icontains=category_filter).distinct()
        
        if not leagues.exists():
            error_msg = f'No se encontraron ligas activas'
            if league_id:
                error_msg += f' con ID {league_id}'
            if category_filter:
                error_msg += f" de categoría '{category_filter}'"
            logger.warning(error_msg)
            return {'status': 'error', 'message': error_msg}
        
        # Usar el sistema unificado para procesar el JSON
        reference_league = leagues.first()
        scraper = FederationScraper(reference_league)
        
        result = scraper.process_json_unified(
            json_url=json_url,
            op_type=op_type,
            filter_by_db_leagues=True
        )
        
        # Enviar email de notificación si hay errores
        if result.get('errors'):
            subject = f'Errores en procesamiento JSON (op={op_type}) - {result.get("leagues_errors", 0)} ligas con problemas'
            message = f'Se encontraron errores en {result.get("leagues_errors", 0)} de {result.get("leagues_processed", 0)} ligas procesadas.\n\n'
            message += 'Errores detallados:\n'
            for error in result.get('errors', []):
                message += f'- {error["league"]}: {error["error"]}\n'
            
            send_technical_alert(subject, message)
        
        return result
        
    except Exception:
        # Relanzar: Celery marca FAILURE y Sentry captura el traceback
        raise

__all__ = [
    'enrich_matches_json_task',
    'enrich_single_league_json_task',
    'enrich_upcoming_matches_task',
    'scrape_and_enrich_all_task',
    'scrape_json_results_task',
    'scrape_json_upcoming_task',
    'process_json_unified_task',
    'cache_federation_logos_task',
]


@shared_task(name='cache_federation_logos')
def cache_federation_logos_task():
    """Guarda en local el escudo de los clubes y equipos que aún no tienen copia.

    Idempotente: solo toca los que tienen ``logo`` vacío, así que los fallos de
    red se reintentan en la siguiente ejecución. Para refrescar un escudo basta
    con vaciar su campo ``logo``.
    """
    from ilovevoley.teams.services import cache_logo

    saved = failed = 0
    clubs = Club.objects.filter(logo='').exclude(federation_id='')
    teams = Team.objects.filter(logo='').exclude(logo_url__isnull=True).exclude(logo_url='')
    for obj in [*clubs, *teams]:
        if cache_logo(obj):
            saved += 1
        else:
            failed += 1
    return {'saved': saved, 'failed': failed}
