# Sistema de Scraping Avanzado - Ligas Históricas y Externas

## Descripción General

El sistema de scraping ha sido expandido para soportar diferentes tipos de ligas con control granular de visibilidad:

- **Ligas Principales**: Se muestran en la aplicación principal (comportamiento actual)
- **Ligas de Referencia**: Solo visibles en admin, relacionadas con nuestro equipo
- **Ligas Históricas**: Datos de temporadas anteriores, solo admin
- **Ligas Externas**: Otras ligas no relacionadas con nuestro equipo, solo admin

## Nuevos Campos del Modelo League

### Campos de Visibilidad
- `visibility_type`: Controla dónde se muestra la liga
- `is_historical`: Indica si es una liga de temporadas anteriores
- `is_our_team_related`: Indica si está relacionada con nuestro equipo

### Tipos de Visibilidad
1. **main**: Principal (mostrar en app)
2. **reference**: Referencia (solo admin)
3. **historical**: Histórica (solo admin)
4. **external**: Externa (solo admin)

## Alta y scraping de ligas históricas, de referencia y externas

```bash
# Propone candidatas históricas (Alevín a Juvenil) de las 5 temporadas anteriores (#404)
docker compose -f docker-compose.dev.yml run --rm web python manage.py discover_historical_leagues --seasons 5
```

No crea ligas: deja `LeagueCandidate` pendientes con `is_historical=True` (también
la tarea `discover_historical_leagues`, sin programar en `config/celery_schedule.py`).
Las de vóley playa las propone `discover_seasonal_beach_leagues`. Al aprobar una
candidata, `LeagueCandidate.approve()` crea la liga con su visibilidad y formato
(histórica, o de referencia con `tournament_3sets` si es playa).

Una liga fuera del descubrimiento (por ejemplo, una externa para comparar) se da de
alta a mano en el admin con su `federation_id`: la señal `post_save` le crea los 3
endpoints. Para traer sus datos de una vez, la acción del admin de ligas
*Sincronizar resultados históricos (una pasada)* encola `scrape_historical_leagues`,
que trae clasificación, calendario y todas las jornadas de resultados (alimenta el
H2H), un job por liga. Solo actúa sobre ligas marcadas `is_historical`.

## Configuración en Admin

### Gestión de Ligas
1. Acceder a `/admin/competitions/league/`
2. Usar filtros por `visibility_type` para organizar ligas
3. Usar acciones masivas (solo superusuarios) para cambiar tipos de ligas:
   - Marcar como ligas principales
   - Marcar como ligas de referencia
   - Marcar como ligas históricas
   - Marcar como ligas externas

### Campos Editables
- `visibility_type`: Tipo de visibilidad
- `is_our_team_related`: Relación con nuestro equipo
- `is_historical`: Si es histórica
- `is_active`: Estado activo

## Casos de Uso

### 1. Análisis Estadístico
```python
# Obtener todas las ligas para análisis
from ilovevoley.competitions.models import League

# Ligas principales (visibles en app)
main_leagues = League.objects.visible_in_app()

# Ligas de referencia (solo admin)
reference_leagues = League.objects.reference_leagues()

# Ligas históricas
historical_leagues = League.objects.historical_leagues()

# Ligas externas
external_leagues = League.objects.external_leagues()

# Todas las ligas para admin
all_leagues = League.objects.all_for_admin()
```

## Configuración de Endpoints Históricos

### Endpoints Conocidos
```python
# Ejemplo de configuración para endpoints históricos
historical_endpoints = [
    {
        'federation_id': '1234',
        'name': 'Liga Nacional 2023-24',
        'season': '2023-24',
        'category': 'Senior',
        'base_url': 'https://www.voleibolib.net',
        'visibility_type': 'historical'
    },
    {
        'federation_id': '1235',
        'name': 'Liga Nacional 2022-23',
        'season': '2022-23',
        'category': 'Senior',
        'base_url': 'https://www.voleibolib.net',
        'visibility_type': 'historical'
    }
]
```

## Ventajas del Sistema

### 1. **Separación de Datos**
- Datos principales vs datos de referencia
- Control granular de visibilidad
- Organización clara por tipo de liga

### 2. **Análisis Estadístico**
- Base de datos completa para análisis
- Comparación con ligas externas
- Datos históricos para tendencias

### 3. **Gestión Eficiente**
- Comandos especializados por tipo
- Interfaz admin mejorada
- Acciones masivas

### 4. **Escalabilidad**
- Fácil agregar nuevas ligas
- Configuración flexible
- Rate limiting integrado

## Consideraciones Técnicas

### Rate Limiting
- Delay configurable entre requests
- Respeto a APIs externas
- Manejo de errores robusto

### Almacenamiento
- Datos históricos no afectan rendimiento de app principal
- Filtrado eficiente en vistas
- Indexación optimizada

### Monitoreo
- Logging detallado
- Modo dry-run para pruebas
- Resumen de operaciones

## Próximos Pasos

1. **Configurar endpoints históricos específicos**
2. **Ejecutar scraping inicial de datos históricos**
3. **Configurar scraping periódico de ligas externas**
4. **Implementar análisis estadístico avanzado**
5. **Crear dashboards de análisis en admin**

## Comandos de Mantenimiento

```bash
# Verificar estado de ligas
docker compose -f docker-compose.dev.yml run --rm web python manage.py shell
>>> from ilovevoley.competitions.models import League
>>> League.objects.filter(visibility_type='external').count()
>>> League.objects.filter(visibility_type='historical').count()

# Limpiar ligas externas antiguas (opcional)
>>> League.objects.filter(visibility_type='external', is_active=False).delete()

# Activar ligas históricas para análisis
>>> League.objects.filter(visibility_type='historical').update(is_active=True)
```
