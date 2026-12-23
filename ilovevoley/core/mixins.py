from django.conf import settings
from django.db.models import Q



def get_club_team_names(tenant):
    """Extrae los nombres de equipos del club desde la organización o fallback.

    Los valores vacíos del JSON se descartan: si se dejaran, un
    ``icontains=''`` casaría con cualquier equipo. Si no queda ningún nombre
    (o el tenant no lo define) se usa el fallback de settings.
    """
    if tenant:
        names = [name for name in (tenant.club_team_names or {}).values() if name]
        if names:
            return names
    fallback = settings.CLUB_TEAM_NAME
    return [fallback]


def get_primary_club_team_name(tenant):
    """Nombre principal del club para filtros por icontains en plantillas."""
    names = get_club_team_names(tenant)
    return names[0] if names else settings.CLUB_TEAM_NAME


def get_tenant_club(tenant):
    """Club federativo vinculado al tenant, si lo tiene."""
    return getattr(tenant, 'club', None) if tenant else None


def is_tenant_team(team, tenant):
    """Indica si un equipo (``Team`` o su nombre en texto) es del club del tenant.

    Mismo criterio que ``get_club_team_filter``, para objetos ya cargados: manda
    la FK ``club`` y el nombre solo decide si el equipo no tiene club. Aquí no se
    usa el fallback de settings: sin nombres propios no se resalta a otro club.
    """
    if not tenant or not team:
        return False
    club_id = getattr(team, 'club_id', None)
    if club_id and tenant.club_id:
        return club_id == tenant.club_id
    team_name = str(getattr(team, 'name', team)).casefold()
    return any(name and name.casefold() in team_name for name in (tenant.club_team_names or {}).values())


def get_club_team_filter(tenant):
    """Retorna un Q que filtra partidos por los equipos del tenant.

    Usa la FK ``Team.club`` cuando el tenant tiene club vinculado y mantiene el
    matching por nombre (``club_team_names``) como fallback para equipos que aún
    no tienen ``club`` asignado (datos históricos). Un equipo con otro club
    nunca entra por nombre: eso aislaría datos de otros tenants.
    """
    q = Q()
    club = get_tenant_club(tenant)
    only_orphans = club is not None

    for name in get_club_team_names(tenant):
        if only_orphans:
            q |= (
                Q(home_team__name__icontains=name, home_team__club__isnull=True) |
                Q(away_team__name__icontains=name, away_team__club__isnull=True) |
                Q(home_team__isnull=True, home_team_text__icontains=name) |
                Q(away_team__isnull=True, away_team_text__icontains=name)
            )
        else:
            q |= (
                Q(home_team__name__icontains=name) |
                Q(away_team__name__icontains=name) |
                Q(home_team_text__icontains=name) |
                Q(away_team_text__icontains=name)
            )

    if only_orphans:
        q |= Q(home_team__club=club) | Q(away_team__club=club)
    return q


def get_club_team_name_filter(tenant):
    """Retorna un Q que filtra equipos (Team) del club del tenant.

    Incluye todos los equipos con la FK al club vinculado y, además, los que
    casan por nombre con ``club_team_names`` cuando todavía no tienen club.
    """
    q = Q()
    club = get_tenant_club(tenant)

    if club is not None:
        q |= Q(club=club)
        for name in get_club_team_names(tenant):
            q |= Q(name__icontains=name, club__isnull=True)
    else:
        for name in get_club_team_names(tenant):
            q |= Q(name__icontains=name)
    return q


