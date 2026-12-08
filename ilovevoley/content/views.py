from collections import Counter, defaultdict
from datetime import timedelta
import logging
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.paginator import Paginator
from django.db.models import Count, F, Max, Q, Window
from django.db.models.functions import RowNumber
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from ilovevoley.competitions.models import League, Match
from ilovevoley.competitions.services.marks import match_marks
from ilovevoley.core.mixins import get_club_team_filter
from ilovevoley.core.models import Category, Season
from ilovevoley.core.season_utils import resolve_season_filter
from ilovevoley.core.tenancy import get_tenant_object_or_404
from ilovevoley.core.tenant_utils import (
    can_moderate_images,
    can_tag_image,
    tenant_access_required,
    user_has_approved_membership,
    user_is_tenant_manager,
)
from ilovevoley.rosters.models import Person
from ilovevoley.teams.models import Team
from ilovevoley.core.email_utils import enqueue_on_commit
from .image_naming import (
    build_descriptive_title,
    get_next_sequence_number,
    is_generic_camera_filename,
)
from .services import apply_image_tags, moderate_image, taggable_persons
from .forms import (
    CommentForm,
    ImageFilterForm,
    ImageModerationForm,
    ImageUploadForm,
    VideoBulkSharedForm,
    VideoEntryFormSet,
    VideoForm,
)
from .favorites import annotate_favorites
from .models import Comment, Image, ImageFavorite, ImageRemovalRequest, SharedUpload, Video
from .services import queue_match_media_push, queue_upload_batch_notifications
from .thumbnails import schedule_thumbnail_generation

logger = logging.getLogger(__name__)

POPULAR_TAGS_CACHE_TTL = 3600


def _coerce_set_number(raw):
    """Convierte el valor de un formulario a un set válido (>=1) o None."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value >= 1 else None


def get_popular_tags(organization, limit=15):
    """Top tags for suggestions; cached per tenant to avoid scanning images each request."""
    cache_key = f'gallery:popular_tags:{organization.pk}'

    def _compute():
        qs = Image.objects.filter(organization=organization, status='approved')
        manual_tags = []
        for tags in qs.exclude(tags='').values_list('tags', flat=True):
            manual_tags.extend(
                [tag.strip().lower() for tag in tags.split(',') if tag.strip()]
            )
        auto_tags = []
        for auto in qs.exclude(auto_tags=[]).values_list('auto_tags', flat=True):
            if isinstance(auto, list):
                auto_tags.extend([tag.lower() for tag in auto])
        all_tags = manual_tags + auto_tags
        if not all_tags:
            return []
        return [tag for tag, _count in Counter(all_tags).most_common(limit)]

    return cache.get_or_set(cache_key, _compute, POPULAR_TAGS_CACHE_TTL)


def gallery_image_stats(organization):
    """Approved/pending/match counts scoped to the current tenant."""
    stats = Image.objects.filter(organization=organization).aggregate(
        total_images=Count('pk', filter=Q(status='approved')),
        pending_images=Count('pk', filter=Q(status='pending')),
        images_with_match=Count(
            'pk', filter=Q(status='approved', match__isnull=False)
        ),
        images_without_match=Count(
            'pk', filter=Q(status='approved', match__isnull=True)
        ),
    )
    return stats


def _covers_by(images_qs, field, ids, *, prefetch=(), user=None):
    """Top 4 images per group in one SQL query (ROW_NUMBER + qualify subquery)."""
    if not ids:
        return {}
    qs = (
        images_qs.filter(**{f'{field}__in': ids})
        .annotate(
            rn=Window(
                RowNumber(),
                partition_by=[F(field)],
                order_by=F('upload_date').desc(),
            )
        )
        .filter(rn__lte=4)
        .order_by(field, '-upload_date')
    )
    if user is not None:
        qs = annotate_favorites(qs, user)
    if prefetch:
        qs = qs.prefetch_related(*prefetch)
    buckets = defaultdict(list)
    for image in qs:
        buckets[getattr(image, field)].append(image)
    return buckets


def build_album_gallery_page(images_qs, page_number, per_page=12, user=None):
    """
    Aggregate albums in SQL, paginate lightweight group rows, hydrate covers for the page.
    Returns (page_obj, total_albums, total_single_images).
    """
    # Clear ORDER BY so GROUP BY aggregations stay valid in PostgreSQL.
    images_qs = images_qs.order_by()

    match_groups = list(
        images_qs.filter(match__isnull=False)
        .values('match_id')
        .annotate(image_count=Count('id'), sort_date=Max('match__match_date'))
    )
    for group in match_groups:
        group['type'] = 'album'

    album_groups = list(
        images_qs.filter(match__isnull=True, album_group_id__isnull=False)
        .values('album_group_id')
        .annotate(
            image_count=Count('id'),
            sort_date=Max('upload_date'),
            album_name=Max('album_name'),
        )
    )
    for group in album_groups:
        group['type'] = 'album_group'

    singles = list(
        images_qs.filter(match__isnull=True, album_group_id__isnull=True)
        .values('id', 'upload_date')
    )
    for single in singles:
        single['type'] = 'single'
        single['image_count'] = 1
        single['sort_date'] = single['upload_date']

    all_items = match_groups + album_groups + singles
    all_items.sort(key=lambda item: item['sort_date'] or timezone.now(), reverse=True)

    paginator = Paginator(all_items, per_page)
    page_obj = paginator.get_page(page_number)
    page_rows = list(page_obj.object_list)

    match_ids = [row['match_id'] for row in page_rows if row['type'] == 'album']
    group_ids = [row['album_group_id'] for row in page_rows if row['type'] == 'album_group']
    single_ids = [row['id'] for row in page_rows if row['type'] == 'single']

    matches = {
        match.id: match
        for match in Match.objects.filter(pk__in=match_ids).select_related(
            'home_team', 'away_team', 'league'
        )
    }

    covers_by_match = _covers_by(images_qs, 'match_id', match_ids, user=user)
    covers_by_group = _covers_by(
        images_qs, 'album_group_id', group_ids, prefetch=('categories',), user=user
    )

    singles_map = {
        image.id: image
        for image in annotate_favorites(
            images_qs.filter(pk__in=single_ids), user
        ).prefetch_related('categories')
    } if single_ids else {}

    hydrated = []
    for row in page_rows:
        if row['type'] == 'album':
            hydrated.append({
                'type': 'album',
                'match': matches[row['match_id']],
                'images': covers_by_match[row['match_id']],
                'image_count': row['image_count'],
            })
        elif row['type'] == 'album_group':
            hydrated.append({
                'type': 'album_group',
                'album_group_id': row['album_group_id'],
                'album_name': row['album_name'] or _('Álbum'),
                'images': covers_by_group[row['album_group_id']],
                'image_count': row['image_count'],
                'upload_date': row['sort_date'],
            })
        else:
            hydrated.append({
                'type': 'single',
                'image': singles_map[row['id']],
                'image_count': 1,
            })

    page_obj.object_list = hydrated
    return page_obj, len(match_groups) + len(album_groups), len(singles)


@tenant_access_required()
def video_list(request):
    videos = Video.objects.select_related(
        'category', 'created_by', 'match__home_team', 'match__away_team', 'match__league'
    ).prefetch_related('comments').filter(
        organization=request.tenant
    )
    categories = Category.objects.filter(is_active=True)
    leagues = League.objects.for_tenant(request.tenant)
    teams = Team.objects.all()
    seasons = Season.objects.all()
    season_filter, selected_season = resolve_season_filter(request)

    # Filtros
    category_filter = request.GET.get('category')
    league_filter = request.GET.get('league')
    team_filter = request.GET.get('team')
    search_query = request.GET.get('search', '').strip()
    show_all = request.GET.get('show_all', '0') == '1'

    # Filtrar por temporada (activa por defecto)
    if season_filter:
        videos = videos.filter(season=season_filter)
    
    # Filtrar por categorías preferidas del usuario si no se especifica otra cosa
    if not category_filter and not show_all and request.user.has_preferred_categories(request.tenant):
        user_categories = request.user.preferred_categories_for(request.tenant)
        videos = videos.filter(category__in=user_categories)
    
    # Aplicar filtro de categoría
    if category_filter:
        videos = videos.filter(category_id=category_filter)
    
    # Aplicar filtro de liga
    if league_filter:
        videos = videos.filter(match__league_id=league_filter)
    
    # Aplicar filtro de equipo
    if team_filter:
        videos = videos.filter(
            Q(match__home_team_id=team_filter) | 
            Q(match__away_team_id=team_filter)
        )
    
    # Aplicar búsqueda de texto (case-insensitive, accent-insensitive)
    if search_query:
        # Buscar en título, descripción y equipos
        videos = videos.filter(
            Q(title__icontains=search_query) |
            Q(description__icontains=search_query) |
            Q(match__home_team__name__icontains=search_query) |
            Q(match__away_team__name__icontains=search_query) |
            Q(match__home_team_text__icontains=search_query) |
            Q(match__away_team_text__icontains=search_query)
        )
    
    # Paginación
    paginator = Paginator(videos, 12)  # 12 videos por página
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    can_add = user_is_tenant_manager(request.user, request.tenant)
    
    # Mensaje de prueba para verificar el sistema de toast (solo para desarrollo)
    if request.GET.get('test_toast'):
        test_type = request.GET.get('test_toast')
        if test_type == 'success':
            messages.success(request, _('¡Toast de éxito funcionando correctamente!'))
        elif test_type == 'error':
            messages.error(request, _('Toast de error funcionando correctamente'))
        elif test_type == 'warning':
            messages.warning(request, _('Toast de advertencia funcionando correctamente'))
        elif test_type == 'info':
            messages.info(request, _('Toast de información funcionando correctamente'))
    
    return render(request, 'content/video_list.html', {
        'page_obj': page_obj,
        'categories': categories,
        'leagues': leagues,
        'teams': teams,
        'seasons': seasons,
        'selected_season': selected_season,
        'season_filtered': 'season' in request.GET,
        'selected_category': category_filter,
        'selected_league': league_filter,
        'selected_team': team_filter,
        'search_query': search_query,
        'can_add': can_add,
        'show_all': show_all,
        'has_preferences': request.user.has_preferred_categories(request.tenant),
    })


@tenant_access_required(manager=True)
def video_create(request):
    if request.method == 'POST':
        form = VideoForm(request.POST, organization=request.tenant)
        if form.is_valid():
            video = form.save(commit=False)
            video.created_by = request.user
            video.organization = request.tenant
            video.save()
            if video.match_id and request.tenant:
                queue_match_media_push(match_id=video.match_id, media_type='video', organization_id=request.tenant.id)
            messages.success(request, _('Vídeo añadido correctamente'))
            return redirect('content:video_list')
    else:
        form = VideoForm(organization=request.tenant)

    return render(request, 'content/video_form.html', {'form': form})


@tenant_access_required(manager=True)
def video_bulk_create(request):
    """Crear múltiples vídeos para el mismo partido en un solo formulario."""
    match_id = request.GET.get('match') or request.POST.get('match_hidden')

    if request.method == 'POST':
        shared_form = VideoBulkSharedForm(request.POST, organization=request.tenant)
        formset = VideoEntryFormSet(request.POST, prefix='videos')

        if shared_form.is_valid() and formset.is_valid():
            match = shared_form.cleaned_data.get('match')
            category = shared_form.cleaned_data.get('category')
            created = 0
            for entry in formset.cleaned_data:
                if entry and not entry.get('DELETE') and entry.get('title') and entry.get('youtube_url'):
                    Video.objects.create(
                        title=entry['title'],
                        youtube_url=entry['youtube_url'],
                        match=match,
                        category=category,
                        set_number=entry.get('set_number'),
                        created_by=request.user,
                        organization=request.tenant,
                    )
                    created += 1

            if created:
                if match and request.tenant:
                    queue_match_media_push(match_id=match.id, media_type='video', organization_id=request.tenant.id)
                messages.success(request, _('%(count)s vídeo(s) añadido(s) correctamente.') % {'count': created})
            else:
                messages.warning(request, _('No se añadió ningún vídeo. Rellena al menos un título y URL.'))
                return render(request, 'content/video_bulk_form.html', {
                    'shared_form': shared_form,
                    'formset': formset,
                })

            if match:
                return redirect('competitions:match_detail', match_id=match.id)
            return redirect('content:video_list')
    else:
        initial_shared = {}
        if match_id:
            initial_shared['match'] = match_id
        shared_form = VideoBulkSharedForm(initial=initial_shared, organization=request.tenant)
        formset = VideoEntryFormSet(prefix='videos')

    return render(request, 'content/video_bulk_form.html', {
        'shared_form': shared_form,
        'formset': formset,
        'match_id': match_id,
    })


@tenant_access_required()
def video_detail(request, video_id):
    video = get_tenant_object_or_404(
        Video.objects, request.tenant, user=request.user, id=video_id
    )

    # Manejar envío de comentarios
    if request.method == 'POST':
        comment_form = CommentForm(request.POST)
        if comment_form.is_valid():
            comment = comment_form.save(commit=False)
            comment.video = video
            comment.user = request.user
            comment.save()
            messages.success(request, _('¡Comentario añadido correctamente!'))
            return redirect('content:video_detail', video_id=video.id)
    else:
        comment_form = CommentForm()
    
    # Cargar comentarios con información del usuario
    comments = video.comments.select_related('user').all()

    # Match.objects excluye withdrawn: no enlazar partidos no visibles (#411)
    linked_match = (
        Match.objects.filter(pk=video.match_id).first() if video.match_id else None
    )

    marks = (
        match_marks(linked_match, video.get_video_id() or '')
        if linked_match else []
    )

    return render(request, 'content/video_detail.html', {
        'marks': marks,
        'video': video,
        'comments': comments,
        'comment_form': comment_form,
        'linked_match': linked_match,
    })


# Parámetros que no son un filtro elegido por el usuario: navegar o ver todo no vacía la galería.
_NON_FILTER_PARAMS = {'page', 'show_all'}


def gallery_paging_context(request, page_obj):
    """Paginación acotada y si hay filtros activos (decide el texto del estado vacío)."""
    return {
        'page_range': page_obj.paginator.get_elided_page_range(
            page_obj.number, on_each_side=1, on_ends=1,
        ),
        'has_active_filters': any(
            value for key, value in request.GET.items() if key not in _NON_FILTER_PARAMS
        ),
    }


@tenant_access_required()
def image_gallery(request):
    """Vista de galería de imágenes con filtros"""
    images = Image.objects.select_related(
        'match__home_team', 'match__away_team', 'match__league',
        'uploaded_by'
    ).prefetch_related('categories').filter(
        organization=request.tenant,
        status='approved',
    ).order_by('-upload_date')
    
    # Variable para controlar si mostrar todo el contenido
    show_all = request.GET.get('show_all', '0') == '1'
    
    # Aplicar filtros
    filter_form = ImageFilterForm(request.GET)
    if filter_form.is_valid():
        search = filter_form.cleaned_data.get('search')
        tags = filter_form.cleaned_data.get('tags')
        image_type = filter_form.cleaned_data.get('image_type')
        match_filter = filter_form.cleaned_data.get('match_filter')
        category = filter_form.cleaned_data.get('category')
        status_filter = filter_form.cleaned_data.get('status')
        
        # Búsqueda general en título, descripción, etiquetas y deportistas etiquetados
        if search:
            matched_persons = Person.objects.filter(
                Q(first_name__icontains=search) | Q(last_name__icontains=search)
            ).values('pk')
            images = images.filter(
                Q(title__icontains=search) | 
                Q(description__icontains=search) |
                Q(tags__icontains=search) |
                Q(persons__in=matched_persons)
            )
        
        # Búsqueda específica por etiquetas (incluye auto_tags)
        if tags:
            tag_queries = Q()
            for tag in tags.split(','):
                tag = tag.strip()
                if tag:
                    tag_queries |= (
                        Q(tags__icontains=tag) |
                        Q(auto_tags__icontains=tag)
                    )
            images = images.filter(tag_queries)
        
        # Filtro por tipo de imagen
        if image_type:
            images = images.filter(image_type=image_type)
        
        # Filtro por partido vinculado
        if match_filter == 'with_match':
            images = images.filter(match__isnull=False)
        elif match_filter == 'without_match':
            images = images.filter(match__isnull=True)
        
        if category:
            images = images.filter(categories=category)
        elif not show_all and request.user.has_preferred_categories(request.tenant):
            # Filtrar por preferencias solo si no hay filtro de categoría específico
            user_categories = request.user.preferred_categories_for(request.tenant)
            images = images.filter(categories__in=user_categories).distinct()
            
        if status_filter:
            images = images.filter(status=status_filter)
    else:
        # Si no hay filtros válidos, aplicar preferencias por defecto
        if not show_all and request.user.has_preferred_categories(request.tenant):
            user_categories = request.user.preferred_categories_for(request.tenant)
            images = images.filter(categories__in=user_categories).distinct()

    # Galería "Fotos de X": filtra por deportista etiquetado, acotado al club.
    tagged_person = None
    person_param = request.GET.get('person')
    if person_param and person_param.isdigit():
        tagged_person = Person.objects.for_tenant(request.tenant).filter(
            pk=person_param
        ).first()
        if tagged_person is not None:
            images = images.filter(persons=tagged_person)

    # Filtrar por temporada (activa por defecto)
    season_filter, selected_season = resolve_season_filter(request)
    if season_filter:
        images = images.filter(season=season_filter)

    images = annotate_favorites(images, request.user)

    # Paginación
    paginator = Paginator(images, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    stats = gallery_image_stats(request.tenant)
    popular_tags = get_popular_tags(request.tenant)

    context = {
        'page_obj': page_obj,
        'filter_form': filter_form,
        'seasons': Season.objects.all(),
        'selected_season': selected_season,
        'total_images': stats['total_images'],
        'pending_images': stats['pending_images'],
        'images_with_match': stats['images_with_match'],
        'images_without_match': stats['images_without_match'],
        'popular_tags': popular_tags,
        'current_filters': request.GET.dict(),
        'show_all': show_all,
        'has_preferences': request.user.has_preferred_categories(request.tenant),
        'view_mode': 'individual',
        'tagged_person': tagged_person,
        'active_season': season_filter,
        **gallery_paging_context(request, page_obj),
    }

    return render(request, 'content/image_gallery.html', context)


@tenant_access_required()
def image_gallery_albums(request):
    """Vista de galería de imágenes agrupadas por partido (álbumes)"""
    # Obtener imágenes con sus partidos relacionados
    images = Image.objects.select_related(
        'match__home_team', 'match__away_team', 'match__league',
        'uploaded_by'
    ).prefetch_related('categories').filter(
        organization=request.tenant,
        status='approved',
    ).order_by('-upload_date')
    
    # Variable para controlar si mostrar todo el contenido
    show_all = request.GET.get('show_all', '0') == '1'
    
    # Aplicar filtros (reutilizar lógica de image_gallery)
    filter_form = ImageFilterForm(request.GET)
    if filter_form.is_valid():
        search = filter_form.cleaned_data.get('search')
        tags = filter_form.cleaned_data.get('tags')
        image_type = filter_form.cleaned_data.get('image_type')
        match_filter = filter_form.cleaned_data.get('match_filter')
        category = filter_form.cleaned_data.get('category')
        status_filter = filter_form.cleaned_data.get('status')
        
        # Búsqueda general en título, descripción, etiquetas y deportistas etiquetados
        if search:
            matched_persons = Person.objects.filter(
                Q(first_name__icontains=search) | Q(last_name__icontains=search)
            ).values('pk')
            images = images.filter(
                Q(title__icontains=search) | 
                Q(description__icontains=search) |
                Q(tags__icontains=search) |
                Q(persons__in=matched_persons)
            )
        
        # Búsqueda específica por etiquetas (incluye auto_tags)
        if tags:
            tag_queries = Q()
            for tag in tags.split(','):
                tag = tag.strip()
                if tag:
                    tag_queries |= (
                        Q(tags__icontains=tag) |
                        Q(auto_tags__icontains=tag)
                    )
            images = images.filter(tag_queries)
        
        # Filtro por tipo de imagen
        if image_type:
            images = images.filter(image_type=image_type)
        
        # Filtro por partido vinculado
        if match_filter == 'with_match':
            images = images.filter(match__isnull=False)
        elif match_filter == 'without_match':
            images = images.filter(match__isnull=True)
        
        if category:
            images = images.filter(categories=category)
        elif not show_all and request.user.has_preferred_categories(request.tenant):
            # Filtrar por preferencias solo si no hay filtro de categoría específico
            user_categories = request.user.preferred_categories_for(request.tenant)
            images = images.filter(categories__in=user_categories).distinct()
            
        if status_filter:
            images = images.filter(status=status_filter)
    else:
        # Si no hay filtros válidos, aplicar preferencias por defecto
        if not show_all and request.user.has_preferred_categories(request.tenant):
            user_categories = request.user.preferred_categories_for(request.tenant)
            images = images.filter(categories__in=user_categories).distinct()

    # Filtrar por temporada (activa por defecto)
    season_filter, selected_season = resolve_season_filter(request)
    if season_filter:
        images = images.filter(season=season_filter)

    page_obj, total_albums, total_single_images = build_album_gallery_page(
        images, request.GET.get('page'), user=request.user
    )
    stats = gallery_image_stats(request.tenant)
    popular_tags = get_popular_tags(request.tenant)

    context = {
        'page_obj': page_obj,
        'filter_form': filter_form,
        'seasons': Season.objects.all(),
        'selected_season': selected_season,
        'total_images': stats['total_images'],
        'pending_images': stats['pending_images'],
        'total_albums': total_albums,
        'total_single_images': total_single_images,
        'popular_tags': popular_tags,
        'current_filters': request.GET.dict(),
        'show_all': show_all,
        'has_preferences': request.user.has_preferred_categories(request.tenant),
        'view_mode': 'albums',
        'active_season': season_filter,
        **gallery_paging_context(request, page_obj),
    }

    return render(request, 'content/image_gallery.html', context)


SHARE_TARGET_ACCEPTED_TYPES = {
    'image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif',
}
SHARE_TARGET_MAX_FILES = 20
SHARE_TARGET_MAX_BYTES = 10 * 1024 * 1024
SHARE_TARGET_TTL = timedelta(hours=24)


def _is_real_image(f):
    """El content-type lo declara el cliente: abrir el fichero es lo único que
    prueba que lo es. verify() no decodifica los píxeles, suficiente para
    descartar cuerpos que no son imagen sin pagar el decode completo."""
    from PIL import Image as PILImage
    from pillow_heif import register_heif_opener
    register_heif_opener()
    try:
        with PILImage.open(f) as img:
            img.verify()
        return True
    except Exception:
        return False
    finally:
        f.seek(0)


def _purge_expired_shared_uploads():
    """Borra filas caducadas una a una: queryset.delete() no invoca el modelo y
    dejaría los ficheros huérfanos en MEDIA_ROOT. Se llama al recibir y al
    consumir, para que el TTL no dependa de que alguien vuelva a compartir."""
    for row in list(SharedUpload.objects.filter(
        created_at__lt=timezone.now() - SHARE_TARGET_TTL
    )):
        row.delete()


@csrf_exempt
@require_POST
def image_share_target(request):
    """Recibe el POST multipart del share target de la PWA (#524).

    Guarda las imágenes válidas en SharedUpload (24 h) y redirige al flujo de
    subida normal. El navegador no puede enviar CSRF aquí: por eso csrf_exempt,
    compensado con gate de sesión+membresía y sin efectos hasta el consumo.
    """
    tenant = getattr(request, 'tenant', None)
    user = request.user
    allowed = (
        user.is_authenticated
        and tenant is not None
        and (user.is_superuser or user_has_approved_membership(user, tenant))
    )
    if not allowed:
        return render(
            request, 'content/share_target_notice.html',
            {'reason': 'auth'}, status=200,
        )

    files = request.FILES.getlist('image')
    valid, rejected = [], []
    for f in files:
        if (
            f.content_type not in SHARE_TARGET_ACCEPTED_TYPES
            or f.size > SHARE_TARGET_MAX_BYTES
            or not _is_real_image(f)
        ):
            rejected.append(f)
        else:
            valid.append(f)

    if not valid:
        return render(
            request, 'content/share_target_notice.html',
            {'reason': 'files' if files else 'empty'}, status=200,
        )

    _purge_expired_shared_uploads()

    kept = valid[:SHARE_TARGET_MAX_FILES]
    dropped = len(valid) - len(kept)
    batch = uuid.uuid4()
    shared_title = (request.POST.get('title') or '')[:255]
    shared_text = request.POST.get('text') or ''
    first_token = None
    for f in kept:
        row = SharedUpload.objects.create(
            batch=batch,
            file=f,
            original_name=f.name[:255],
            content_type=f.content_type or '',
            owner=user,
            organization=tenant,
            shared_title=shared_title,
            shared_text=shared_text,
        )
        if first_token is None:
            first_token = row.token

    if rejected:
        messages.error(
            request,
            _('%(n)s archivo(s) no admitidos: solo JPG, PNG, WebP o HEIC de hasta 10 MB.')
            % {'n': len(rejected)},
        )
    if dropped:
        messages.error(
            request,
            _('Demasiadas fotos: se han descartado %(n)s (máximo %(max)s por compartir).')
            % {'n': dropped, 'max': SHARE_TARGET_MAX_FILES},
        )

    if len(kept) == 1:
        return redirect(f"{reverse('content:image_upload')}?share={first_token}")
    return redirect(f"{reverse('content:image_bulk_upload')}?share={batch}")


@tenant_access_required()
def image_upload(request):
    """Vista para subir imágenes"""
    share_row = None
    if request.method == 'POST':
        share_token = request.POST.get('share_token')
        if share_token:
            _purge_expired_shared_uploads()
            try:
                share_row = SharedUpload.objects.filter(
                    token=share_token, owner=request.user, organization=request.tenant
                ).first()
            except (ValueError, ValidationError):
                share_row = None
            if not share_row:
                messages.error(request, _('El enlace de la foto compartida ya no es válido.'))
                form = ImageUploadForm(request.POST, request.FILES, organization=request.tenant)
            else:
                restored = SimpleUploadedFile(
                    share_row.original_name or 'compartida.jpg',
                    share_row.file.read(),
                    content_type=share_row.content_type or 'image/jpeg',
                )
                form = ImageUploadForm(
                    request.POST, {'image': restored}, organization=request.tenant
                )
        else:
            form = ImageUploadForm(request.POST, request.FILES, organization=request.tenant)
        if form.is_valid():
            image = form.save(commit=False)
            image.uploaded_by = request.user
            image.organization = request.tenant

            if not image.title or is_generic_camera_filename(image.title):
                seq = get_next_sequence_number(
                    match=image.match,
                    organization=request.tenant,
                )
                if image.match:
                    image.title = build_descriptive_title(match=image.match, seq=seq)
                else:
                    image.title = build_descriptive_title(base_title=_('Foto'), seq=seq)

            # Si el usuario es superuser, aprobar directamente sin pasar por Vision API
            enqueue_vision = False
            if request.user.is_superuser:
                image.status = 'approved'
                image.moderated_by = request.user
                image.moderation_date = timezone.now()
                image.moderation_notes = _('Aprobada automáticamente por superusuario')
                image.vision_api_checked = False
                image.vision_api_safe = True
                image.vision_api_details = {'skipped': 'Superuser approval - bypassed Vision API'}
                logger.info(f"Imagen aprobada automáticamente para superusuario {request.user.username}")
            elif getattr(settings, 'GOOGLE_VISION_ENABLED', False):
                # Vision en Celery tras commit; el signal no debe avisar hasta el resultado
                image._skip_pending_email = True
                enqueue_vision = True

            image.save()
            if enqueue_vision:
                from ilovevoley.content.tasks import analyze_image_with_vision_task
                enqueue_on_commit(analyze_image_with_vision_task, image.id, True)

            try:
                schedule_thumbnail_generation(image)
            except Exception as e:
                logger.error(f"Error generando miniaturas para '{image.title}': {e}")

            # Asignar categorías
            categories_to_add = []
            
            # Prioridad 1: Si hay match, usar categorías del partido
            if image.match:
                match = image.match
                if match.home_team and match.home_team.category:
                    categories_to_add.append(match.home_team.category)
                if match.away_team and match.away_team.category:
                    categories_to_add.append(match.away_team.category)
                if match.league:
                    categories_to_add.extend(list(match.league.categories.all()))
            
            # Prioridad 2: Si no hay match, usar categorías seleccionadas manualmente
            if not categories_to_add:
                category_ids = form.cleaned_data.get('categories', [])
                if category_ids:
                    categories_to_add = list(category_ids)
            
            # Asignar categorías (eliminar duplicados)
            if categories_to_add:
                # Convertir a set para eliminar duplicados, luego a list
                unique_categories = list(set(categories_to_add))
                image.categories.set(unique_categories)
            
            # Mensaje dinámico según el estado de la imagen
            if image.status == 'approved':
                auto_tags_msg = (
                    _(' Se detectaron automáticamente las etiquetas: %(tags)s.') % {'tags': ', '.join(image.auto_tags[:3])}
                ) if image.auto_tags else ''
                messages.success(request, _('Imagen subida y aprobada automáticamente.') + auto_tags_msg)
            else:
                auto_tags_msg = (
                    _(' Se detectaron automáticamente las etiquetas: %(tags)s.') % {'tags': ', '.join(image.auto_tags[:3])}
                ) if image.auto_tags else ''
                messages.success(request, _('Imagen subida correctamente. Está pendiente de moderación.') + auto_tags_msg)

            # Solo se avisa de contenido ya visible: `match_detail` únicamente muestra
            # imágenes aprobadas. Una imagen pendiente se avisa al aprobarse (Vision o
            # moderación), no en la subida.
            if image.status == 'approved' and image.match_id and request.tenant:
                queue_match_media_push(match_id=image.match_id, media_type='photo', organization_id=request.tenant.id)

            if share_row:
                share_row.delete()

            return redirect('content:image_gallery')
        else:
            # El formulario no es válido, mostrar errores
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, _('%(field)s: %(error)s') % {'field': field, 'error': error})
    else:
        # Pre-cargar partido si se pasa en la URL
        initial_data = {}
        match_id = request.GET.get('match')
        if match_id:
            try:
                match = Match.objects.get(id=match_id)
                initial_data['match'] = match
            except Match.DoesNotExist:
                pass

        share_param = request.GET.get('share')
        if share_param:
            _purge_expired_shared_uploads()
            try:
                share_row = SharedUpload.objects.filter(
                    token=share_param, owner=request.user, organization=request.tenant
                ).first()
            except (ValueError, ValidationError):
                share_row = None
            if not share_row:
                messages.error(request, _('El enlace de la foto compartida ya no es válido.'))
        if share_row:
            if share_row.shared_title and not is_generic_camera_filename(share_row.shared_title):
                initial_data['title'] = share_row.shared_title[:200]
            if share_row.shared_text:
                initial_data['description'] = share_row.shared_text

        form = ImageUploadForm(initial=initial_data, organization=request.tenant)

    # Obtener partidos recientes para sugerir (solo pasados + el próximo)
    club_query = get_club_team_filter(request.tenant)

    now = timezone.now()

    # Partidos del pasado (últimos 10)
    # (withdrawn excluidos automáticamente por el manager)
    past_matches = Match.objects.select_related(
        'home_team', 'away_team', 'league'
    ).filter(club_query, match_date__lt=now).order_by('-match_date')[:10]

    # Próximo partido futuro (solo uno)
    next_match = Match.objects.select_related(
        'home_team', 'away_team', 'league'
    ).filter(club_query, match_date__gte=now).order_by('match_date').first()

    # Combinar ambos querysets
    if next_match:
        # Convertir a lista para combinar y ordenar
        recent_matches = list(past_matches) + [next_match]
        recent_matches.sort(key=lambda x: x.match_date, reverse=True)
    else:
        recent_matches = list(past_matches)
    
    context = {
        'form': form,
        'recent_matches': recent_matches,
        'shared_upload': share_row,
    }
    
    return render(request, 'content/image_upload.html', context)


@tenant_access_required()
def image_bulk_upload(request):
    """Vista para subir múltiples imágenes a la vez"""
    if request.method == 'POST':
        uploaded_files = request.FILES.getlist('images')
        share_batch = request.POST.get('share_batch')
        share_rows = []
        if share_batch and not uploaded_files:
            _purge_expired_shared_uploads()
            try:
                share_rows = list(SharedUpload.objects.filter(
                    batch=share_batch, owner=request.user, organization=request.tenant
                ))
            except (ValueError, ValidationError):
                share_rows = []
            if share_rows:
                uploaded_files = [
                    SimpleUploadedFile(
                        row.original_name or f'compartida_{row.pk}.jpg',
                        row.file.read(),
                        content_type=row.content_type or 'image/jpeg',
                    )
                    for row in share_rows
                ]
            else:
                messages.error(request, _('El enlace de las fotos compartidas ya no es válido.'))
                return redirect('content:image_bulk_upload')
        
        if not uploaded_files:
            messages.error(request, _('No se seleccionaron imágenes.'))
            return redirect('content:image_bulk_upload')
        
        # Datos compartidos para todas las imágenes
        season_id = request.POST.get('season') or None
        shared_data = {
            'uploaded_by': request.user,
            'image_type': request.POST.get('image_type', 'other'),
            'season_id': season_id,
            'set_number': _coerce_set_number(request.POST.get('set_number')),
            'organization': request.tenant,
        }
        
        # Match y categorías opcionales compartidos
        match_id = request.POST.get('match')
        if match_id:
            try:
                shared_data['match'] = Match.objects.get(id=match_id)
            except Match.DoesNotExist:
                pass
        
        # Verificar si se está agregando a álbum existente
        album_group_id = None
        album_name = ''
        create_album = False
        existing_album_id = request.POST.get('existing_album_id')
        if existing_album_id and not match_id:
            try:
                album_uuid = uuid.UUID(existing_album_id)
                # Verificar que álbum existe
                existing_images = Image.objects.filter(album_group_id=album_uuid)
                if existing_images.exists():
                    album_group_id = album_uuid
                    album_name = existing_images.first().album_name or _('Álbum')
                    shared_data['album_group_id'] = album_group_id
                    shared_data['album_name'] = album_name
                else:
                    messages.error(request, _('El álbum especificado no existe.'))
                    return redirect('content:image_bulk_upload')
            except (ValueError, ValidationError):
                messages.error(request, _('ID de álbum inválido.'))
                return redirect('content:image_bulk_upload')
        else:
            # Código original: crear nuevo álbum si se marca
            create_album = request.POST.get('create_album') == 'on'
            album_name = request.POST.get('album_name', '').strip()
            if create_album and not match_id:
                if not album_name:
                    messages.error(request, _('El nombre del álbum es obligatorio cuando se agrupan imágenes.'))
                    return redirect('content:image_bulk_upload')
                album_group_id = uuid.uuid4()
                shared_data['album_group_id'] = album_group_id
                shared_data['album_name'] = album_name
        
        # Etiquetas compartidas y título base compartido
        shared_tags = request.POST.get('tags', '').strip()
        shared_title = request.POST.get('shared_title', '').strip()

        base_match = shared_data.get('match')
        base_album_name = shared_data.get('album_name', '')
        base_album_id = shared_data.get('album_group_id')

        start_seq = get_next_sequence_number(
            match=base_match,
            album_group_id=base_album_id,
            base_title=shared_title,
            organization=request.tenant,
        )

        # Procesar cada imagen de forma optimizada
        success_count = 0
        approved_count = 0
        errors = []
        pending_ids = []
        vision_ids = []
        failed_idx = set()

        for idx, uploaded_file in enumerate(uploaded_files):
            try:
                # Validar tipo y tamaño de archivo
                content_type = getattr(uploaded_file, 'content_type', '') or ''
                if not content_type.startswith('image/'):
                    errors.append(_('%(name)s: No es una imagen válida') % {'name': uploaded_file.name})
                    failed_idx.add(idx)
                    continue

                if uploaded_file.size > 10 * 1024 * 1024:  # 10MB
                    errors.append(_('%(name)s: Archivo demasiado grande (máx 10MB)') % {'name': uploaded_file.name})
                    failed_idx.add(idx)
                    continue

                # Obtener título y descripción individual con formateo descriptivo
                raw_title = request.POST.get(f'title_{idx}', '').strip()
                original_base_name = uploaded_file.name.rsplit('.', 1)[0]
                seq_for_file = start_seq + success_count

                if raw_title and raw_title != original_base_name and not is_generic_camera_filename(raw_title):
                    title = raw_title
                elif base_match:
                    title = build_descriptive_title(match=base_match, seq=seq_for_file)
                elif base_album_name:
                    title = build_descriptive_title(album_name=base_album_name, seq=seq_for_file)
                elif shared_title:
                    title = build_descriptive_title(base_title=shared_title, seq=seq_for_file)
                elif raw_title and not is_generic_camera_filename(raw_title):
                    title = raw_title
                else:
                    title = build_descriptive_title(base_title=_('Foto'), seq=seq_for_file)

                description = request.POST.get(f'description_{idx}', '')

                # Crear imagen
                image = Image(
                    image=uploaded_file,
                    title=title,
                    description=description,
                    tags=shared_tags,
                    **shared_data
                )

                # Si el usuario es superuser, aprobar directamente sin pasar por Vision API
                enqueue_vision = False
                if request.user.is_superuser:
                    image.status = 'approved'
                    image.moderated_by = request.user
                    image.moderation_date = timezone.now()
                    image.moderation_notes = _('Aprobada automáticamente por superusuario')
                    image.vision_api_checked = False
                    image.vision_api_safe = True
                    image.vision_api_details = {'skipped': 'Superuser approval - bypassed Vision API'}
                    logger.info(f"Imagen aprobada automáticamente para superusuario {request.user.username}")
                else:
                    # Bulk: nunca N emails individuales; Vision en background si está habilitado
                    image._skip_pending_email = True
                    if getattr(settings, 'GOOGLE_VISION_ENABLED', False):
                        enqueue_vision = True

                # Guardar imagen
                image.save()
                if image.status == 'pending':
                    pending_ids.append(image.id)
                elif image.status == 'approved':
                    approved_count += 1
                if enqueue_vision:
                    vision_ids.append(image.id)

                try:
                    schedule_thumbnail_generation(image)
                except Exception as e:
                    logger.error(f"Error generando miniaturas para '{title}': {e}")

                # Asignar categorías
                categories_to_add = []

                # Prioridad 1: Si hay match, usar categorías del partido
                if 'match' in shared_data and shared_data['match']:
                    match = shared_data['match']
                    if match.home_team and match.home_team.category:
                        categories_to_add.append(match.home_team.category)
                    if match.away_team and match.away_team.category:
                        categories_to_add.append(match.away_team.category)
                    if match.league:
                        categories_to_add.extend(list(match.league.categories.all()))

                # Prioridad 2: Si no hay match, usar categorías seleccionadas manualmente
                if not categories_to_add:
                    category_ids = request.POST.getlist('categories')
                    if category_ids:
                        categories_to_add = Category.objects.filter(id__in=category_ids)

                # Asignar categorías (eliminar duplicados)
                if categories_to_add:
                    # Convertir a set para eliminar duplicados, luego a list
                    unique_categories = list(set(categories_to_add))
                    image.categories.set(unique_categories)

                success_count += 1
                logger.info(f"Imagen subida exitosamente: {title} por {request.user.username}")

            except Exception as e:
                logger.error(f"Error procesando {uploaded_file.name}: {str(e)}")
                errors.append(_('%(name)s: %(error)s') % {'name': uploaded_file.name, 'error': str(e)})
                failed_idx.add(idx)

        # Solo se consumen las filas que llegaron a Image: una fallo mantiene su
        # fila temporal para poder reintentar (spec §6 de #524).
        for idx, row in enumerate(share_rows):
            if idx not in failed_idx:
                row.delete()

        if vision_ids or pending_ids:
            from ilovevoley.content.tasks import analyze_image_with_vision_task
            from ilovevoley.core.tasks import notify_images_pending_batch_task

            vision_ids_copy = list(vision_ids)
            pending_ids_copy = list(pending_ids)

            def _enqueue_bulk_followups():
                for image_id in vision_ids_copy:
                    analyze_image_with_vision_task.delay(image_id, False)
                if pending_ids_copy and settings.EMAIL_NOTIFICATIONS.get('image_pending', True):
                    notify_images_pending_batch_task.delay(pending_ids_copy)

            from django.db import transaction
            transaction.on_commit(_enqueue_bulk_followups)

        # Mensajes de resultado
        if success_count > 0:
            messages.success(request, _('✅ %(count)s imagen(es) subida(s) correctamente.') % {'count': success_count})

        if errors:
            for error in errors[:5]:  # Mostrar máximo 5 errores
                messages.warning(request, error)
            if len(errors) > 5:
                messages.warning(request, _('... y %(count)s error(es) más.') % {'count': len(errors) - 5})

        if success_count > 0:
            # Despachar notificación push asíncrona al club si se creó un nuevo álbum
            tenant = getattr(request, 'tenant', None)
            if tenant and create_album and not match_id:
                from ilovevoley.core.i18n import push_message
                from ilovevoley.users.tasks import notify_web_push_organization_task
                album_url = (
                    reverse('content:album_group_images', args=[album_group_id])
                    if album_group_id
                    else reverse('content:image_gallery')
                )
                notify_web_push_organization_task.delay(
                    organization_id=tenant.id,
                    **push_message(lambda: (
                        _('Nuevo Álbum'),
                        _('Se han subido nuevas fotos: %(album)s') % {'album': album_name}
                        if album_name else _('Se han subido nuevas fotos'),
                    )),
                    url=album_url,
                    category_ids=[int(c) for c in request.POST.getlist('categories') if c.isdigit()],
                    notification_type='new_album',
                )

            # Solo se avisa si hay alguna imagen ya visible en el partido: las
            # pendientes de moderación avisan al aprobarse (#286).
            if tenant and match_id and approved_count:
                try:
                    queue_match_media_push(match_id=int(match_id), media_type='photo', organization_id=tenant.id)
                except (TypeError, ValueError):
                    pass

            # Redirigir al álbum si se agregaron fotos a uno existente
            existing_album_id = request.POST.get('existing_album_id')
            if share_batch and failed_idx:
                # Éxito parcial (share target): las filas que fallaron siguen vivas.
                # Sin ?share= el usuario nunca las ve y caducan sin reintento (#529).
                return redirect(f"{reverse('content:image_bulk_upload')}?share={share_batch}")
            if existing_album_id:
                messages.success(
                    request,
                    _('✅ %(count)s imagen(es) agregada(s) al álbum correctamente.') % {'count': success_count}
                )
                return redirect('content:album_group_images', album_group_id=existing_album_id)
            else:
                return redirect('content:image_gallery')
        else:
            if share_batch:
                # Sin éxito: devolver al usuario al lote pendiente (?share=) en vez
                # de a un formulario vacío que le haría perder las fotos compartidas.
                return redirect(f"{reverse('content:image_bulk_upload')}?share={share_batch}")
            return redirect('content:image_bulk_upload')
    
    # GET request
    # Pre-cargar álbum existente si se proporciona en URL
    existing_album = None
    album_group_id_param = request.GET.get('album_group_id')
    if album_group_id_param:
        try:
            # Validar formato UUID
            album_uuid = uuid.UUID(album_group_id_param)

            # Verificar que el álbum existe
            album_images = Image.objects.filter(
                album_group_id=album_uuid
            ).select_related('uploaded_by')

            if album_images.exists():
                first_image = album_images.first()
                existing_album = {
                    'album_group_id': str(album_uuid),
                    'album_name': first_image.album_name or _('Álbum'),
                    'image_count': album_images.count(),
                    'upload_date': first_image.upload_date,
                }
        except (ValueError, ValidationError):
            # UUID inválido, ignorar
            pass

    # Pre-cargar partido si se pasa en la URL
    selected_match = None
    match_id = request.GET.get('match')
    if match_id:
        try:
            selected_match = Match.objects.get(id=match_id)
        except Match.DoesNotExist:
            pass
    
    # Obtener partidos recientes para sugerir (solo pasados + el próximo)
    club_query = get_club_team_filter(request.tenant)

    now = timezone.now()

    # Partidos del pasado (últimos 10)
    # (withdrawn excluidos automáticamente por el manager)
    past_matches = Match.objects.select_related(
        'home_team', 'away_team', 'league'
    ).filter(club_query, match_date__lt=now).order_by('-match_date')[:10]

    # Próximo partido futuro (solo uno)
    next_match = Match.objects.select_related(
        'home_team', 'away_team', 'league'
    ).filter(club_query, match_date__gte=now).order_by('match_date').first()

    # Combinar ambos querysets
    if next_match:
        # Convertir a lista para combinar y ordenar
        recent_matches = list(past_matches) + [next_match]
        recent_matches.sort(key=lambda x: x.match_date, reverse=True)
    else:
        recent_matches = list(past_matches)

    # Obtener categorías activas
    categories = Category.objects.filter(is_active=True).order_by('name')

    # Tipos de imagen
    image_types = Image.IMAGE_TYPES

    shared_rows = []
    share_param = request.GET.get('share')
    if share_param:
        _purge_expired_shared_uploads()
        try:
            shared_rows = list(SharedUpload.objects.filter(
                batch=share_param, owner=request.user, organization=request.tenant
            ))
        except (ValueError, ValidationError):
            shared_rows = []
        if not shared_rows:
            messages.error(request, _('El enlace de las fotos compartidas ya no es válido.'))

    context = {
        'recent_matches': recent_matches,
        'categories': categories,
        'image_types': image_types,
        'seasons': Season.objects.all(),
        'current_season': Season.objects.current(),
        'selected_match': selected_match,
        'existing_album': existing_album,
        'shared_rows': shared_rows,
    }

    return render(request, 'content/image_bulk_upload.html', context)


UPLOAD_IDEMPOTENCY_TTL = 24 * 3600
ALLOWED_QUEUE_IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif')


@tenant_access_required()
@require_POST
def image_queue_upload_api(request):
    """Endpoint unitario idempotente para la cola de subida de fotos (#611)."""
    tenant = request.tenant
    raw_upload_id = (request.POST.get('client_upload_id') or '').strip()
    client_upload_uuid = None
    if raw_upload_id:
        try:
            client_upload_uuid = uuid.UUID(raw_upload_id)
        except (ValueError, TypeError):
            return JsonResponse(
                {'ok': False, 'error': _('Identificador de subida no válido.')},
                status=400,
            )

    idem_key = (
        f'upload_idempotency:{tenant.id}:{request.user.id}:{client_upload_uuid}'
        if client_upload_uuid
        else None
    )
    if idem_key:
        existing_id = cache.get(idem_key)
        if existing_id:
            existing_img = Image.objects.filter(
                pk=existing_id, organization=tenant, uploaded_by=request.user
            ).first()
            if existing_img is not None:
                return JsonResponse({
                    'ok': True,
                    'image_id': existing_img.id,
                    'title': existing_img.title,
                    'status': existing_img.status,
                    'deduplicated': True,
                })

    uploaded_file = request.FILES.get('image')
    if not uploaded_file:
        return JsonResponse(
            {'ok': False, 'error': _('No se recibió ninguna imagen.')},
            status=400,
        )

    if uploaded_file.size > 10 * 1024 * 1024:
        return JsonResponse(
            {'ok': False, 'error': _('El archivo es demasiado grande. Tamaño máximo: 10MB')},
            status=400,
        )

    lower_name = (uploaded_file.name or '').lower()
    content_type = getattr(uploaded_file, 'content_type', '') or ''
    if not lower_name.endswith(ALLOWED_QUEUE_IMAGE_EXTENSIONS) and not content_type.startswith('image/'):
        return JsonResponse(
            {'ok': False, 'error': _('Formato no válido. Use JPG, PNG, WebP o HEIC')},
            status=400,
        )

    image_type = request.POST.get('image_type') or 'other'
    valid_types = {choice[0] for choice in Image.IMAGE_TYPES}
    if image_type not in valid_types:
        image_type = 'other'

    match = None
    match_id_raw = (request.POST.get('match') or '').strip()
    if match_id_raw:
        club_query = get_club_team_filter(tenant)
        try:
            match = Match.objects.filter(club_query, pk=int(match_id_raw)).first()
        except (ValueError, TypeError):
            match = None
        if match is None:
            return JsonResponse(
                {'ok': False, 'error': _('El partido seleccionado no es válido.')},
                status=400,
            )

    season_id = None
    season_raw = (request.POST.get('season') or '').strip()
    if season_raw:
        try:
            if Season.objects.filter(pk=int(season_raw)).exists():
                season_id = int(season_raw)
        except (ValueError, TypeError):
            season_id = None

    album_group_id = None
    album_name = (request.POST.get('album_name') or '').strip()[:200]
    create_album = request.POST.get('create_album') in ('on', 'true', '1')
    raw_album_id = (request.POST.get('album_group_id') or request.POST.get('existing_album_id') or '').strip()

    if raw_album_id and not match:
        try:
            album_uuid = uuid.UUID(raw_album_id)
        except (ValueError, TypeError):
            return JsonResponse(
                {'ok': False, 'error': _('ID de álbum inválido.')},
                status=400,
            )
        if Image.objects.filter(album_group_id=album_uuid).exclude(organization=tenant).exists():
            return JsonResponse(
                {'ok': False, 'error': _('El álbum especificado no existe.')},
                status=400,
            )
        existing_in_tenant = Image.objects.filter(
            album_group_id=album_uuid, organization=tenant
        ).first()
        if existing_in_tenant is not None:
            album_group_id = album_uuid
            if not album_name:
                album_name = existing_in_tenant.album_name or _('Álbum')
        elif create_album:
            if not album_name:
                return JsonResponse(
                    {'ok': False, 'error': _('El nombre del álbum es obligatorio cuando se agrupan imágenes.')},
                    status=400,
                )
            album_group_id = album_uuid
        else:
            return JsonResponse(
                {'ok': False, 'error': _('El álbum especificado no existe.')},
                status=400,
            )

    raw_tags = (request.POST.get('tags') or '').strip()
    cleaned_tags = ''
    if raw_tags:
        tag_list = [t.strip().lower() for t in raw_tags.split(',') if t.strip()][:10]
        cleaned_tags = ', '.join(t[:30] for t in tag_list)

    shared_title = (request.POST.get('shared_title') or '').strip()[:200]
    raw_title = (request.POST.get('title') or '').strip()[:200]
    original_base_name = (uploaded_file.name or '').rsplit('.', 1)[0]

    seq = get_next_sequence_number(
        match=match,
        album_group_id=album_group_id,
        base_title=shared_title,
        organization=tenant,
    )

    if raw_title and raw_title != original_base_name and not is_generic_camera_filename(raw_title):
        title = raw_title
    elif match:
        title = build_descriptive_title(match=match, seq=seq)
    elif album_name:
        title = build_descriptive_title(album_name=album_name, seq=seq)
    elif shared_title:
        title = build_descriptive_title(base_title=shared_title, seq=seq)
    elif raw_title and not is_generic_camera_filename(raw_title):
        title = raw_title
    else:
        title = build_descriptive_title(base_title=_('Foto'), seq=seq)

    description = (request.POST.get('description') or '').strip()

    image = Image(
        image=uploaded_file,
        title=title,
        description=description,
        tags=cleaned_tags,
        image_type=image_type,
        match=match,
        season_id=season_id,
        set_number=_coerce_set_number(request.POST.get('set_number')) if match else None,
        album_group_id=album_group_id,
        album_name=album_name if album_group_id else '',
        uploaded_by=request.user,
        organization=tenant,
    )

    enqueue_vision = False
    if request.user.is_superuser:
        image.status = 'approved'
        image.moderated_by = request.user
        image.moderation_date = timezone.now()
        image.moderation_notes = _('Aprobada automáticamente por superusuario')
        image.vision_api_checked = False
        image.vision_api_safe = True
        image.vision_api_details = {'skipped': 'Superuser approval - bypassed Vision API'}
    else:
        image._skip_pending_email = True
        if getattr(settings, 'GOOGLE_VISION_ENABLED', False):
            enqueue_vision = True

    try:
        image.save()
    except Exception:
        return JsonResponse(
            {'ok': False, 'error': _('El archivo no es una imagen válida.')},
            status=400,
        )

    try:
        schedule_thumbnail_generation(image)
    except Exception as exc:
        logger.error("Error generando miniaturas para '%s': %s", image.title, exc)

    categories_to_add = []
    if match:
        if match.home_team and match.home_team.category:
            categories_to_add.append(match.home_team.category)
        if match.away_team and match.away_team.category:
            categories_to_add.append(match.away_team.category)
        if match.league:
            categories_to_add.extend(list(match.league.categories.all()))
    if not categories_to_add:
        raw_cats = request.POST.getlist('categories')
        cat_ids = [int(c) for c in raw_cats if str(c).isdigit()]
        if cat_ids:
            categories_to_add = list(Category.objects.filter(id__in=cat_ids, is_active=True))
    if categories_to_add:
        image.categories.set(list(set(categories_to_add)))

    if idem_key:
        cache.set(idem_key, image.id, timeout=UPLOAD_IDEMPOTENCY_TTL)

    if enqueue_vision:
        from ilovevoley.content.tasks import analyze_image_with_vision_task
        enqueue_on_commit(analyze_image_with_vision_task, image.id, False)

    batch_id = (request.POST.get('batch_id') or '').strip() or str(client_upload_uuid or uuid.uuid4())
    cat_ids_for_push = [c.id for c in categories_to_add]
    queue_upload_batch_notifications(
        organization_id=tenant.id,
        batch_id=batch_id,
        image_id=image.id,
        is_pending=(image.status == 'pending'),
        is_new_album=bool(create_album and album_group_id and not match),
        album_group_id=str(album_group_id) if album_group_id else None,
        album_name=album_name,
        category_ids=cat_ids_for_push,
    )

    if image.status == 'approved' and image.match_id:
        queue_match_media_push(
            match_id=image.match_id,
            media_type='photo',
            organization_id=tenant.id,
        )

    return JsonResponse({
        'ok': True,
        'image_id': image.id,
        'title': image.title,
        'status': image.status,
        'deduplicated': False,
    })


@tenant_access_required()
def image_detail(request, image_id):
    """Vista de detalle de imagen"""
    image = get_tenant_object_or_404(
        annotate_favorites(
            Image.objects.select_related(
                'match__home_team', 'match__away_team', 'match__league',
                'uploaded_by', 'moderated_by'
            ).prefetch_related('categories'),
            request.user,
        ),
        request.tenant, user=request.user, id=image_id,
    )

    # Solo mostrar imágenes aprobadas a usuarios normales (managers/admins del tenant pueden ver pendientes)
    if not user_is_tenant_manager(request.user, request.tenant) and image.status != 'approved':
        messages.error(request, _('Imagen no disponible.'))
        return redirect('content:image_gallery')
    
    # Imágenes relacionadas del mismo partido
    related_images = annotate_favorites(
        Image.objects.for_tenant(request.tenant).filter(
            match=image.match,
            status='approved'
        ).exclude(id=image.id),
        request.user,
    )[:6]

    can_tag = can_tag_image(request.user, request.tenant, image)

    # Retirada: puede pedirla el deportista etiquetado o su familia (#362).
    my_tagged_persons = image.persons.filter(
        Q(user=request.user) | Q(parents=request.user)
    )
    pending_removal = ImageRemovalRequest.objects.filter(
        image=image, status='pending'
    ).first()

    context = {
        'image': image,
        'related_images': related_images,
        'tagged_persons': image.persons.all().order_by('last_name', 'first_name'),
        'can_tag': can_tag,
        'taggable_persons': taggable_persons(image.match, request.tenant) if can_tag else [],
        'selected_person_ids': set(image.persons.values_list('id', flat=True)),
        'is_family': my_tagged_persons.exists(),
        'can_request_removal': my_tagged_persons.exists() and pending_removal is None,
        'pending_removal': pending_removal,
    }

    return render(request, 'content/image_detail.html', context)


@tenant_access_required()
@require_POST
def image_removal_request(request, image_id):
    """Registra la petición de retirada de una foto por un deportista o su familia."""
    image = get_tenant_object_or_404(
        Image.objects, request.tenant, id=image_id, status='approved'
    )

    person = image.persons.filter(
        Q(user=request.user) | Q(parents=request.user)
    ).first()
    if person is None:
        raise PermissionDenied

    if ImageRemovalRequest.objects.filter(image=image, status='pending').exists():
        messages.info(request, _('Ya hay una solicitud de retirada pendiente para esta foto.'))
        return redirect('content:image_detail', image_id=image.id)

    ImageRemovalRequest.objects.create(
        organization=request.tenant,
        image=image,
        image_title=image.title,
        person=person,
        requested_by=request.user,
        reason=request.POST.get('reason', '').strip()[:500],
    )
    messages.success(request, _('Solicitud enviada. Un administrador la revisará.'))
    return redirect('content:image_detail', image_id=image.id)


def _warn_tagged_without_consent(request, persons):
    """Avisa de las fichas etiquetadas sin consentimiento de imagen (#122)."""
    names = [p.full_name for p in persons if p.image_consent == Person.ImageConsent.NONE]
    if names:
        messages.warning(
            request,
            _('Sin consentimiento de imagen: %(names)s. Revisa si la foto debe publicarse.')
            % {'names': ', '.join(names)},
        )


@tenant_access_required()
@require_POST
def image_tag(request, image_id):
    """Guarda las etiquetas de deportistas de una imagen individual."""
    image = get_tenant_object_or_404(Image.objects, request.tenant, id=image_id)

    if not can_tag_image(request.user, request.tenant, image):
        raise PermissionDenied

    person_ids = request.POST.getlist('person_ids')
    # Solo se etiquetan fichas del club: `for_tenant` descarta ids de otro tenant.
    persons = Person.objects.for_tenant(request.tenant).filter(pk__in=person_ids)
    apply_image_tags(
        request.user, request.tenant, [image], persons,
        replace=request.POST.get('action') != 'add',
    )

    messages.success(request, _('Etiquetas actualizadas.'))
    _warn_tagged_without_consent(request, persons)
    return redirect('content:image_detail', image_id=image.id)


@tenant_access_required(staff=True)
def image_tag_bulk(request):
    """Etiquetado en lote de las imágenes de un partido o álbum."""
    match = None
    images = Image.objects.for_tenant(request.tenant).filter(status='approved').order_by('-upload_date')

    match_id = request.GET.get('match') or request.POST.get('match')
    album_id = request.GET.get('album') or request.POST.get('album')

    if match_id and match_id.isdigit():
        # Acotado al club: un partido de otro tenant devuelve 404, no revela datos.
        match = get_tenant_object_or_404(
            Match.objects, request.tenant, user=request.user, id=match_id
        )
        images = images.filter(match=match)
        title = f'{match.home_team_display} vs {match.away_team_display}'
    elif album_id:
        images = images.filter(album_group_id=album_id)
        title = images.values_list('album_name', flat=True).first() or _('Álbum')
    else:
        raise Http404(_('No se indicó álbum ni partido'))

    if request.method == 'POST':
        image_ids = request.POST.getlist('image_ids')
        person_ids = request.POST.getlist('person_ids')
        replace = request.POST.get('action') != 'add'
        selected = images.filter(pk__in=image_ids)
        persons = Person.objects.for_tenant(request.tenant).filter(pk__in=person_ids)
        changed = apply_image_tags(
            request.user, request.tenant, selected, persons, replace=replace
        )
        messages.success(
            request,
            _('Etiquetas actualizadas en %(count)s imágenes.') % {'count': changed},
        )
        if changed:
            _warn_tagged_without_consent(request, persons)
        next_url = request.POST.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(next_url)
        if match is not None:
            return redirect('content:match_images', match_id=match.id)
        return redirect('content:album_group_images', album_group_id=album_id)

    page_obj = Paginator(images, 24).get_page(request.GET.get('page'))
    context = {
        'title': title,
        'match': match,
        'album_group_id': album_id,
        'page_obj': page_obj,
        'total_images': page_obj.paginator.count,
        'taggable_persons': taggable_persons(match, request.tenant),
        'next': request.get_full_path(),
    }
    return render(request, 'content/image_tag_bulk.html', context)


@tenant_access_required()
def match_images(request, match_id):
    """Vista de imágenes de un partido específico"""
    match = get_tenant_object_or_404(
        Match.objects.select_related('home_team', 'away_team', 'league'),
        request.tenant, user=request.user, id=match_id,
    )
    
    images = annotate_favorites(
        Image.objects.for_tenant(request.tenant).filter(
            match=match,
            status='approved'
        ).select_related('uploaded_by'),
        request.user,
    )

    sort = request.GET.get('sort')
    if sort == 'liked':
        images = images.order_by('-favorite_count', '-upload_date')
    else:
        sort = 'recent'
        images = images.order_by('-upload_date')

    # Paginación
    paginator = Paginator(images, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'match': match,
        'page_obj': page_obj,
        'all_images': images,
        'total_images': page_obj.paginator.count,
        'sort': sort,
        'download_zip_url': reverse('content:match_album_zip', args=[match.id]),
    }

    return render(request, 'content/match_images.html', context)


@tenant_access_required()
def album_group_images(request, album_group_id):
    """Vista de imágenes de un álbum de grupo (sin partido)"""
    # album_group_id ya viene como UUID desde la URL (gracias al path converter <uuid:album_group_id>)
    images = annotate_favorites(
        Image.objects.for_tenant(request.tenant).filter(
            album_group_id=album_group_id,
            status='approved'
        ).select_related('uploaded_by').prefetch_related('categories'),
        request.user,
    )

    if not images.exists():
        raise Http404(_("Álbum no encontrado"))

    # El nombre y la fecha del álbum salen de la subida más reciente, no del
    # orden elegido para la galería (que puede ser "más gustadas").
    first_image = images.order_by('-upload_date').first()

    sort = request.GET.get('sort')
    if sort == 'liked':
        images = images.order_by('-favorite_count', '-upload_date')
    else:
        sort = 'recent'
        images = images.order_by('-upload_date')

    # Paginación
    paginator = Paginator(images, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    # Preparar información del álbum
    album_info = {
        'album_group_id': album_group_id,
        'album_name': first_image.album_name or _('Álbum'),
        'upload_date': first_image.upload_date,
        'categories': first_image.categories.all(),
        'image_type': first_image.get_image_type_display(),
    }
    
    context = {
        'album': album_info,
        'page_obj': page_obj,
        'all_images': images,
        'total_images': page_obj.paginator.count,
        'sort': sort,
        'download_zip_url': reverse(
            'content:album_group_zip', args=[album_group_id],
        ),
    }

    return render(request, 'content/album_group_images.html', context)


# ---------------------------------------------------------------------------
# Vistas de moderación de imágenes
# ---------------------------------------------------------------------------

@tenant_access_required(staff=True)
def image_moderation(request):
    """Vista de moderación para admins y managers del tenant actual."""
    images = Image.objects.select_related(
        'match__home_team', 'match__away_team', 'match__league',
        'uploaded_by'
    ).prefetch_related('categories').filter(status='pending').for_tenant(
        request.tenant
    ).annotate(
        no_consent_count=Count(
            'persons', filter=Q(persons__image_consent=Person.ImageConsent.NONE), distinct=True
        )
    ).order_by('upload_date')
    
    # Paginación
    paginator = Paginator(images, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'page_obj': page_obj,
        'pending_count': page_obj.paginator.count,
    }
    
    return render(request, 'content/image_moderation.html', context)


@tenant_access_required(staff=True)
def image_moderate_action(request, image_id):
    """Acción de moderación individual acotada al tenant actual."""
    image = get_tenant_object_or_404(
        Image.objects, request.tenant, id=image_id, status='pending'
    )
    
    if request.method == 'POST':
        form = ImageModerationForm(request.POST, instance=image)
        if form.is_valid():
            action = form.cleaned_data['action']
            notes = form.cleaned_data['moderation_notes']
            
            moderate_image(
                actor=request.user,
                tenant=request.tenant,
                image=image,
                decision=action,
                notes=notes,
            )
            
            action_text = _('aprobada') if action == 'approve' else _('rechazada')
            messages.success(request, _('Imagen %(action)s correctamente.') % {'action': action_text})
            return redirect('content:image_moderation')
    else:
        form = ImageModerationForm()
    
    context = {
        'image': image,
        'form': form,
        'persons_without_consent': image.persons.filter(image_consent=Person.ImageConsent.NONE),
    }
    
    return render(request, 'content/image_moderate.html', context)


@tenant_access_required(staff=True)
def image_moderate_bulk(request):
    """Moderación masiva de imágenes acotada al tenant actual."""
    if request.method == 'POST':
        action = request.POST.get('action')
        image_ids = request.POST.getlist('image_ids')
        notes = request.POST.get('notes', '')
        
        if action in ['approve', 'reject'] and image_ids:
            images = Image.objects.filter(
                id__in=image_ids, status='pending'
            ).for_tenant(request.tenant)
            count = 0
            for image in images:
                try:
                    moderate_image(
                        actor=request.user,
                        tenant=request.tenant,
                        image=image,
                        decision=action,
                        notes=notes,
                        validate_permission=False,
                    )
                    count += 1
                except ValueError:
                    continue
            
            action_text = _('aprobadas') if action == 'approve' else _('rechazadas')
            messages.success(request, _('%(count)s imágenes %(action)s.') % {'count': count, 'action': action_text})
        
        return redirect('content:image_moderation')
    
    return redirect('content:image_moderation')


@ratelimit(key='user_or_ip', rate='30/m', block=True)
@login_required
@require_POST
def moderate_image_api(request, image_id):
    """API para moderar una imagen vía AJAX con aislamiento por organización."""
    tenant = getattr(request, 'tenant', None)
    if not can_moderate_images(request.user, tenant):
        return JsonResponse({'success': False, 'error': _('Permiso denegado')}, status=403)

    try:
        if tenant is not None:
            image = Image.objects.get(id=image_id, organization=tenant, status='pending')
        elif request.user.is_superuser:
            image = Image.objects.get(id=image_id, status='pending')
        else:
            return JsonResponse({'success': False, 'error': _('Permiso denegado')}, status=403)

        action = request.POST.get('action')  # 'approve' o 'reject'
        notes = request.POST.get('notes', '')
        
        if action not in ['approve', 'reject']:
            return JsonResponse({
                'success': False,
                'error': _('Acción no válida')
            }, status=400)
        
        moderate_image(
            actor=request.user,
            tenant=tenant,
            image=image,
            decision=action,
            notes=notes,
        )
        
        action_text = _('aprobada') if action == 'approve' else _('rechazada')
        
        return JsonResponse({
            'success': True,
            'message': _('Imagen "%(title)s" %(action)s correctamente') % {'title': image.title, 'action': action_text},
            'image_title': image.title,
            'action': action
        })
        
    except Image.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': _('Imagen no encontrada o ya moderada')
        }, status=404)
    except Exception as e:
        logger.error(f"Error moderando imagen {image_id}: {str(e)}")
        return JsonResponse({
            'success': False,
            'error': _('Error interno del servidor')
        }, status=500)


@ratelimit(key='user_or_ip', rate='120/m', block=True)
@login_required
@require_POST
def toggle_image_favorite(request, image_id):
    """Marca o desmarca una foto como favorita del usuario actual (AJAX).

    Solo se pueden marcar fotos aprobadas y visibles en el tenant resuelto:
    una foto de otra organización devuelve 404 aunque se conozca su id.
    """
    tenant = getattr(request, 'tenant', None)
    if tenant is None:
        return JsonResponse({'success': False, 'error': _('Permiso denegado')}, status=403)

    image = Image.objects.for_tenant(tenant).filter(
        id=image_id, status='approved'
    ).first()
    if image is None:
        return JsonResponse({'success': False, 'error': _('Imagen no encontrada')}, status=404)

    favorite, created = ImageFavorite.objects.get_or_create(
        image=image, user=request.user
    )
    if not created:
        favorite.delete()

    return JsonResponse({
        'success': True,
        'favorited': created,
        'count': image.favorites.count(),
    })


@tenant_access_required()
def favorite_images(request):
    """Listado de las fotos favoritas del usuario en el tenant actual."""
    images = annotate_favorites(
        Image.objects.for_tenant(request.tenant).filter(
            status='approved', favorites__user=request.user
        ).select_related('uploaded_by').prefetch_related('categories'),
        request.user,
    ).order_by('-favorites__created_at', '-upload_date')

    paginator = Paginator(images, 12)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'content/favorite_images.html', {
        'page_obj': page_obj,
        'total_images': page_obj.paginator.count,
    })



__all__ = [
    'video_list',
    'video_create',
    'video_bulk_create',
    'video_detail',
    'image_gallery',
    'image_gallery_albums',
    'image_upload',
    'image_share_target',
    'image_bulk_upload',
    'image_queue_upload_api',
    'image_detail',
    'match_images',
    'album_group_images',
    'image_moderation',
    'image_moderate_action',
    'image_moderate_bulk',
    'moderate_image_api',
    'toggle_image_favorite',
    'favorite_images',
]
