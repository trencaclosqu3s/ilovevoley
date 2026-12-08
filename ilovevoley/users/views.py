import json
import logging

from django.conf import settings
from django.db.models import Q
from django.shortcuts import render, redirect
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponseBadRequest, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST
from django.views.i18n import set_language
from django_ratelimit.decorators import ratelimit
from ilovevoley.core.image_utils import InvalidImageError, decode_cropped_image
from ilovevoley.core.models import Organization
from ilovevoley.core.tenant_utils import ensure_pending_membership, user_has_approved_membership
from .forms import (
    NotificationPreferencesForm,
    ParentInfoForm,
    UserIdentityForm,
    UserProfileForm,
)
from .models import WebPushSubscription
from .webpush import is_valid_push_endpoint


@login_required
def pending_approval(request):
    """Vista para usuarios que están pendientes de aprobación"""
    tenant = getattr(request, 'tenant', None)
    if tenant and user_has_approved_membership(request.user, tenant):
        return redirect('profile')
    if not tenant and request.user.is_approved:
        return redirect('profile')

    # Usuario autenticado sin membresía en este club: registra la solicitud para
    # que el admin del tenant tenga algo que aprobar (miembro de otro club o
    # alta con Google resuelta en el dominio raíz).
    if tenant:
        ensure_pending_membership(request.user, tenant)

    # Una cuenta ya activada que entra en un club nuevo "solicita unirse"; una
    # cuenta recién creada simplemente espera su aprobación.
    joining_club = request.user.is_approved

    # Si el usuario no tiene parent_info, mostrar formulario para completarlo
    if not request.user.parent_info:
        if request.method == 'POST':
            form = ParentInfoForm(request.POST, instance=request.user)
            if form.is_valid():
                form.save()

                messages.success(request, _('Información familiar guardada correctamente. Tu cuenta será revisada pronto.'))
                return redirect('pending_approval')
        else:
            form = ParentInfoForm(instance=request.user)
        
        return render(request, 'users/pending_approval.html', {
            'user': request.user,
            'form': form,
            'needs_parent_info': True,
            'joining_club': joining_club,
        })
    
    # Si ya tiene parent_info, solo mostrar mensaje de espera
    return render(request, 'users/pending_approval.html', {
        'user': request.user,
        'needs_parent_info': False,
        'joining_club': joining_club,
    })


@login_required
def profile_view(request):
    """Vista principal de perfil de usuario unificada con 3 pestañas (perfil, avisos, calendario)."""
    user = request.user
    tenant = getattr(request, 'tenant', None)
    active_tab = request.GET.get('tab', 'perfil')
    if active_tab not in ('perfil', 'avisos', 'calendario'):
        active_tab = 'perfil'

    if request.method == 'POST':
        action_tab = request.POST.get('tab', '')
        is_avisos_post = (
            action_tab == 'avisos'
            or 'save_avisos' in request.POST
            or any(
                k.startswith(('preferred_categories_', 'followed_teams_', 'notification_types_'))
                for k in request.POST
            )
        )
        if is_avisos_post:
            avisos_form = NotificationPreferencesForm(request.POST, user=user, organization=tenant)
            if avisos_form.is_valid():
                avisos_form.save(user)
                has_device_push = request.POST.get('has_device_push_subscription') == '1'
                if has_device_push:
                    messages.success(request, _('Preferencias de avisos guardadas correctamente.'))
                    return redirect(f"{reverse('profile')}?tab=avisos")
                else:
                    messages.warning(request, _('Preferencias guardadas. Un paso más: activa los avisos en este móvil.'))
                    return redirect(f"{reverse('profile')}?tab=avisos#activar")
            else:
                messages.error(request, _('Por favor corrige los errores en el formulario.'))
                active_tab = 'avisos'
                identity_form = UserIdentityForm(instance=user)
        else:
            identity_form = UserIdentityForm(request.POST, request.FILES, instance=user)
            cropped_avatar_data = request.POST.get('cropped_avatar_data')
            if cropped_avatar_data:
                try:
                    user.avatar = decode_cropped_image(cropped_avatar_data)
                except InvalidImageError as e:
                    messages.error(request, str(e))
            if identity_form.is_valid():
                identity_form.save()
                messages.success(request, _('Tu perfil ha sido actualizado correctamente.'))
                return redirect(f"{reverse('profile')}?tab=perfil")
            else:
                messages.error(request, _('Por favor corrige los errores en el formulario.'))
                active_tab = 'perfil'
                avisos_form = NotificationPreferencesForm(user=user, organization=tenant)
    else:
        identity_form = UserIdentityForm(instance=user)
        avisos_form = NotificationPreferencesForm(user=user, organization=tenant)

    orgs = user.profile_organizations(tenant=tenant)
    preferences_by_org = {
        pref.organization_id: list(pref.categories.all())
        for pref in (
            user.category_preferences.filter(organization__in=orgs)
            .prefetch_related('categories')
        )
    }

    from .forms import AVAILABLE_NOTIFICATION_TYPES
    from collections import defaultdict

    disabled_notifications = defaultdict(set)
    for notif_pref in user.notification_preferences.filter(organization__in=orgs, is_enabled=False):
        disabled_notifications[notif_pref.organization_id].add(notif_pref.notification_type)

    organization_preferences = []
    has_any_preferences = False
    for org in orgs:
        categories = preferences_by_org.get(org.id, [])
        disabled = disabled_notifications.get(org.id, set())
        active_notifs = [label for val, label in AVAILABLE_NOTIFICATION_TYPES if val not in disabled]
        if categories:
            has_any_preferences = True
        organization_preferences.append({
            'organization': org,
            'categories': categories,
            'notification_types': active_notifs,
        })

    story_page = None
    if tenant is not None:
        from django.core.paginator import Paginator
        from ilovevoley.competitions.models import StoryComposition

        story_page = Paginator(
            StoryComposition.objects.filter(user=user, organization=tenant)
            .select_related('match__home_team', 'match__away_team'),
            12,
        ).get_page(request.GET.get('creaciones'))

    # Tarjeta «Vincúlate» (#531): con club se ofrece siempre; si ya hay vínculos
    # aparece plegada (#553), para poder añadir otro hijo/a o vincular la ficha.
    from ilovevoley.rosters.forms import PersonLinkRequestForm
    from ilovevoley.rosters.link_requests import has_own_person

    link_form = None
    has_own = False
    children_count = 0
    if tenant is not None:
        has_own = has_own_person(user)
        children_count = user.children.count()
        link_form = PersonLinkRequestForm(user=user, organization=tenant)

    return render(request, 'users/profile.html', {
        'story_page': story_page,
        'user': user,
        'organization_preferences': organization_preferences,
        'has_any_preferences': has_any_preferences,
        'preferred_categories': user.preferred_categories_for(tenant),
        'active_tab': active_tab,
        'identity_form': identity_form,
        'avisos_form': avisos_form,
        'link_form': link_form,
        'has_own_person': has_own,
        'children_count': children_count,
        'has_links': has_own or children_count > 0,
    })


@login_required
def profile_edit(request):
    """Vista de edición delegada a /profile/ con compatibilidad para URLs existentes."""
    tenant = getattr(request, 'tenant', None)
    if request.method == 'POST':
        form = UserProfileForm(
            request.POST, request.FILES, instance=request.user, organization=tenant
        )
        if form.is_valid():
            cropped_avatar_data = request.POST.get('cropped_avatar_data')
            if cropped_avatar_data:
                try:
                    request.user.avatar = decode_cropped_image(cropped_avatar_data)
                except InvalidImageError as e:
                    messages.error(request, str(e))
                    return redirect(f"{reverse('profile')}?tab=perfil")
            form.save()
            has_avisos = any(
                k.startswith(('preferred_categories_', 'followed_teams_', 'notification_types_'))
                for k in request.POST
            )
            if has_avisos:
                has_device_push = request.POST.get('has_device_push_subscription') == '1'
                if has_device_push:
                    messages.success(request, _('Preferencias de avisos guardadas correctamente.'))
                    return redirect(f"{reverse('profile')}?tab=avisos")
                else:
                    messages.warning(request, _('Preferencias guardadas. Un paso más: activa los avisos en este móvil.'))
                    return redirect(f"{reverse('profile')}?tab=avisos#activar")
            else:
                messages.success(request, _('Tu perfil ha sido actualizado correctamente.'))
                return redirect(f"{reverse('profile')}?tab=perfil")
        else:
            messages.error(request, _('Por favor corrige los errores en el formulario.'))
            return redirect(f"{reverse('profile')}?tab=perfil")

    tab = request.GET.get('tab', '')
    if tab == 'avisos' or tab == 'push' or 'push-notifications' in request.META.get('HTTP_REFERER', ''):
        return redirect(f"{reverse('profile')}?tab=avisos")
    return redirect(f"{reverse('profile')}?tab=perfil")


@login_required
@require_POST
def dismiss_onboarding(request):
    """Descarta la checklist de bienvenida familiar (#533).

    Se guarda en la cuenta, no en el dispositivo: no vuelve a aparecer en
    ningún navegador del usuario.
    """
    request.user.onboarding_dismissed_at = timezone.now()
    request.user.save(update_fields=['onboarding_dismissed_at'])
    return redirect('profile')


@require_POST
def set_user_language(request):
    """Cambia el idioma de la interfaz.

    Persiste la preferencia en el perfil cuando hay sesión autenticada y delega
    en la vista estándar de Django, que fija la cookie ``django_language`` y
    redirige a ``next``.
    """
    language = request.POST.get('language')
    if request.user.is_authenticated and language in dict(settings.LANGUAGES):
        if request.user.preferred_language != language:
            request.user.preferred_language = language
            request.user.save(update_fields=['preferred_language'])
    return set_language(request)


@login_required
@require_POST
def get_calendar_token(request):
    """Vista AJAX para generar y obtener el token de calendario del usuario"""
    try:
        # Generar el token si no existe
        token = request.user.get_or_create_calendar_token()
        
        # Construir la URL completa
        calendar_path = reverse('competitions:calendar_feed', args=[token])
        calendar_url = request.build_absolute_uri(calendar_path)
        
        return JsonResponse({
            'success': True,
            'calendar_url': calendar_url,
            'token': token
        })
    except Exception:
        # El detalle va al log, no al cliente: str(e) puede filtrar internos.
        logger.exception('Error generando el token de calendario')
        return JsonResponse({
            'success': False,
            'error': _('No se ha podido generar el enlace del calendario.')
        }, status=500)


# ==============================================================================
# Vistas de autenticación protegidas por rate limiting
# ==============================================================================
from allauth.account import views as allauth_views
from django.utils.decorators import method_decorator
from django_ratelimit.decorators import ratelimit
from django_ratelimit.exceptions import Ratelimited
from ilovevoley.core.ratelimit_utils import (
    credential_fingerprint,
    normalize_credential,
    ratelimit_post_email_key,
    ratelimit_post_login_key,
    record_global_failure,
    reset_global_failures,
)
from ilovevoley.core.views import custom_429

logger = logging.getLogger(__name__)


def _find_inactive_approved_user(credential):
    """Cuenta desactivada (no rechazada) que casa con la credencial de login.

    Una cuenta desactivada por inactividad conserva ``is_approved=True``; una
    rechazada en moderación lo mantiene en False. Solo las primeras entran en el
    circuito de solicitud de reactivación.
    """
    if not credential:
        return None
    User = get_user_model()
    return User.objects.filter(
        Q(username__iexact=credential) | Q(email__iexact=credential),
        is_active=False,
        is_approved=True,
    ).first()


@method_decorator(ratelimit(key='ip', rate='5/m', method='POST', block=True), name='post')
@method_decorator(ratelimit(key=ratelimit_post_login_key, rate='5/m', method='POST', block=True), name='post')
class RatelimitedLoginView(allauth_views.LoginView):
    """
    Inicio de sesión protegido contra fuerza bruta por IP y por usuario/credencial.

    Además del límite per-IP + credencial (PR #200, que evita el DoS de cuenta),
    un contador global por credencial acota la fuerza bruta distribuida desde
    muchas IPs (#202). El contador solo se alimenta de intentos fallidos y se
    resetea con un login correcto: un tercero nunca puede dejar sin acceso a la
    cuenta, por mucho que reparta fallos entre IPs.
    """

    def form_invalid(self, form):
        credential = normalize_credential(self.request.POST.get('login'))
        if credential:
            count = record_global_failure('login', credential)
            # Se toleran hasta AUTH_GLOBAL_LOGIN_FAILURE_THRESHOLD fallos; a
            # partir del siguiente (N+1) los intentos fallidos reciben 429.
            if count > settings.AUTH_GLOBAL_LOGIN_FAILURE_THRESHOLD:
                logger.warning(
                    "auth.global_login_threshold_exceeded credential_fp=%s count=%s",
                    credential_fingerprint(credential),
                    count,
                )
                return custom_429(self.request, exception=Ratelimited())
        return super().form_invalid(form)

    def form_valid(self, form):
        # Las credenciales de una cuenta desactivada son correctas, así que no
        # pasa por form_invalid: allauth deja el usuario en `form.user`. Si la
        # cuenta está desactivada pero aprobada (inactividad), se le ofrece
        # pedir la reactivación en lugar del aviso genérico de "cuenta inactiva".
        user = getattr(form, 'user', None)
        if user is not None and not user.is_active and user.is_approved:
            return render(self.request, 'users/reactivation_request.html', {
                'credential': self.request.POST.get('login', ''),
                'already_requested': user.reactivation_requested_at is not None,
            })
        credential = normalize_credential(self.request.POST.get('login'))
        if credential:
            reset_global_failures('login', credential)
        return super().form_valid(form)


@method_decorator(ratelimit(key='ip', rate='3/m', method='POST', block=True), name='post')
class RatelimitedSignupView(allauth_views.SignupView):
    """Registro de usuarios protegido contra creación masiva de cuentas por IP."""
    pass


@method_decorator(ratelimit(key='ip', rate='3/m', method='POST', block=True), name='post')
@method_decorator(ratelimit(key=ratelimit_post_email_key, rate='3/m', method='POST', block=True), name='post')
class RatelimitedPasswordResetView(allauth_views.PasswordResetView):
    """
    Solicitud de recuperación de contraseña limitada por IP y por email destino.

    Un tope global por email (#202) frena el flood distribuido de emails de reset
    desde muchas IPs. Al no existir señal de "acierto" en este flujo, toda
    petición cuenta: se prioriza acotar el envío masivo de correos
    (AUTH_GLOBAL_RESET_THRESHOLD por AUTH_GLOBAL_FAILURE_WINDOW_SECONDS, más
    estricto en volumen que el umbral de login) aunque el coste sea que un
    tercero pueda retrasar el reset de una víctima durante la ventana.
    """

    def form_valid(self, form):
        # La comprobación debe preceder SIEMPRE a super(): allauth dispara el
        # envío del email dentro de su form_valid, así que solo interceptando
        # antes se evita enviar correo en las peticiones bloqueadas.
        email = normalize_credential(form.cleaned_data.get('email'))
        if email:
            # En reset no hay señal de acierto: TODA petición válida cuenta
            # (también las legítimas), por eso el umbral es bajo en volumen.
            count = record_global_failure('reset', email)
            if count > settings.AUTH_GLOBAL_RESET_THRESHOLD:
                logger.warning(
                    "auth.global_reset_threshold_exceeded email_fp=%s count=%s",
                    credential_fingerprint(email),
                    count,
                )
                return custom_429(self.request, exception=Ratelimited())
        return super().form_valid(form)


@method_decorator(ratelimit(key='ip', rate='3/m', method='POST', block=True), name='post')
class RatelimitedPasswordResetFromKeyView(allauth_views.PasswordResetFromKeyView):
    """Establecimiento de contraseña desde enlace firmado protegido por IP."""
    pass


@login_required
@require_POST
def regenerate_calendar_token(request):
    """Vista AJAX para regenerar el token de calendario del usuario"""
    try:
        # Forzar la regeneración del token
        import secrets
        request.user.calendar_token = secrets.token_urlsafe(32)
        request.user.save(update_fields=['calendar_token'])
        
        # Construir la URL completa con el nuevo token
        calendar_path = reverse('competitions:calendar_feed', args=[request.user.calendar_token])
        calendar_url = request.build_absolute_uri(calendar_path)
        
        return JsonResponse({
            'success': True,
            'calendar_url': calendar_url,
            'token': request.user.calendar_token
        })
    except Exception:
        # El detalle va al log, no al cliente: str(e) puede filtrar internos.
        logger.exception('Error generando el token de calendario')
        return JsonResponse({
            'success': False,
            'error': _('No se ha podido generar el enlace del calendario.')
        }, status=500)


@require_GET
def webpush_vapid_key(request):
    """Devuelve la clave pública VAPID para suscripción Web Push en el cliente."""
    public_key = getattr(settings, 'VAPID_PUBLIC_KEY', '')
    return JsonResponse({'public_key': public_key})


@require_POST
@ratelimit(key='ip', rate='30/h', block=True)
def webpush_subscribe(request):
    """Registra o renueva una suscripción de navegador a notificaciones Web Push."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return HttpResponseBadRequest(_('JSON inválido'))

    endpoint = (data.get('endpoint') or '').strip()
    raw_keys = data.get('keys')
    keys = raw_keys if isinstance(raw_keys, dict) else {}
    p256dh = (keys.get('p256dh') or '').strip()
    auth = (keys.get('auth') or '').strip()
    user_agent = (data.get('user_agent') or request.META.get('HTTP_USER_AGENT', ''))[:500]

    if not endpoint or not p256dh or not auth:
        return HttpResponseBadRequest(_('Faltan parámetros obligatorios de la suscripción (endpoint, p256dh, auth)'))

    # El endpoint lo elige el cliente y el worker hace POST a esa URL: sin lista
    # blanca el endpoint anónimo sería un SSRF ciego contra la red interna.
    if not is_valid_push_endpoint(endpoint):
        return HttpResponseBadRequest(_('Endpoint de suscripción no válido'))

    user = request.user if request.user.is_authenticated else None

    # Determinar tenant: del middleware de organización o, si no hay dominio de
    # club, de la membresía aprobada del usuario. Nunca un club arbitrario.
    organization = getattr(request, 'tenant', None)
    if not organization and user is not None:
        organization = (
            Organization.objects.filter(
                memberships__user=user,
                memberships__is_approved=True,
                is_active=True,
            )
            .order_by('id')
            .first()
        )

    if not organization:
        return JsonResponse({'success': False, 'error': _('No hay club activo')}, status=400)

    # Una suscripción con dueño solo la renueva su dueño; las anónimas pueden reclamarse al iniciar sesión.
    existing = WebPushSubscription.objects.filter(endpoint=endpoint).first()
    if existing and existing.user_id and existing.user_id != getattr(user, 'id', None):
        return JsonResponse({'success': False, 'error': _('Suscripción de otro usuario')}, status=403)

    WebPushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={
            'user': user,
            'organization': organization,
            'p256dh': p256dh,
            'auth': auth,
            'user_agent': user_agent,
        },
    )
    return JsonResponse({'success': True})


@require_POST
def webpush_unsubscribe(request):
    """Elimina una suscripción de navegador."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return HttpResponseBadRequest(_('JSON inválido'))

    endpoint = (data.get('endpoint') or '').strip()
    if endpoint:
        qs = WebPushSubscription.objects.filter(endpoint=endpoint)
        if request.user.is_authenticated:
            qs = qs.filter(Q(user=request.user) | Q(user__isnull=True))
        else:
            qs = qs.filter(user__isnull=True)
        qs.delete()

    return JsonResponse({'success': True})


@ratelimit(key='ip', rate='5/m', method='POST', block=True)
@ratelimit(key=ratelimit_post_login_key, rate='5/m', method='POST', block=True)
def request_reactivation(request):
    """Solicitud pública de reactivación de una cuenta desactivada por inactividad (#327).

    La persona llega aquí al intentar entrar con una cuenta desactivada. Un POST
    marca la solicitud (una sola vez por cuenta) y avisa a los moderadores; no
    inicia sesión ni concede acceso. La respuesta es siempre la misma para no
    revelar si la cuenta existe o si ya había pedido la reactivación.
    """
    from ilovevoley.core.email_utils import enqueue_on_commit
    from ilovevoley.core.tasks import notify_reactivation_pending_task
    from .tasks import _get_user_primary_tenant

    if request.method == 'POST':
        credential = normalize_credential(request.POST.get('login'))
        user = _find_inactive_approved_user(credential)
        if user is not None and user.reactivation_requested_at is None:
            user.reactivation_requested_at = timezone.now()
            user.save(update_fields=['reactivation_requested_at'])
            tenant = getattr(request, 'tenant', None) or _get_user_primary_tenant(user)
            enqueue_on_commit(
                notify_reactivation_pending_task,
                user.pk,
                tenant.pk if tenant else None,
            )
        return render(request, 'users/reactivation_request_sent.html')

    return render(request, 'users/reactivation_request.html', {
        'credential': request.GET.get('login', ''),
    })


@ratelimit(key='ip', rate='10/m', block=True)
def deactivate_account_view(request, token):
    """Permite al usuario auto-desactivar su cuenta en 1 clic a través de un token firmado (#327).

    Protegido contra escáneres de correo y bots: GET muestra la pantalla de confirmación,
    POST realiza la desactivación definitiva.
    """
    from .tokens import verify_deactivation_token

    target_user = verify_deactivation_token(token)
    if not target_user:
        return render(request, 'users/deactivate_account_invalid.html', status=400)

    if not target_user.is_active:
        return render(request, 'users/deactivate_account_success.html', {
            'target_user': target_user,
            'already_deactivated': True,
        })

    if request.method == 'POST':
        target_user.is_active = False
        target_user.save(update_fields=['is_active'])
        target_user.web_push_subscriptions.all().delete()
        return render(request, 'users/deactivate_account_success.html', {
            'target_user': target_user,
            'already_deactivated': False,
        })

    return render(request, 'users/deactivate_account_confirm.html', {
        'target_user': target_user,
        'token': token,
    })


@ratelimit(key='ip', rate='10/m', block=True)
@login_required
@require_POST
def request_data_export(request):
    from ilovevoley.core.email_utils import enqueue_on_commit
    from .models import DataExport
    from .privacy import active_export_for
    from .tasks import build_data_export_task

    user = request.user
    if active_export_for(user):
        messages.info(
            request,
            _('Ya hay una exportación en proceso. Recibirás el enlace por correo.'),
        )
        return redirect('profile')

    export = DataExport.objects.create(
        user=user,
        status=DataExport.Status.PENDING,
    )

    tenant = getattr(request, 'tenant', None)
    tenant_id = tenant.pk if tenant else None
    if not tenant_id:
        membership = user.memberships.filter(is_approved=True).first()
        if membership:
            tenant_id = membership.organization_id

    enqueue_on_commit(build_data_export_task, export.pk, tenant_id)
    messages.success(
        request,
        _('Estamos preparando la exportación de tus datos. Te enviaremos un correo con el enlace cuando esté lista.'),
    )
    return redirect('profile')


@ratelimit(key='ip', rate='10/m', block=True)
def download_data_export(request, token):
    from ilovevoley.core.protected_media import serve_protected_file
    from .privacy import export_for_token

    export = export_for_token(token)
    if not export or not export.file:
        return render(request, 'users/data_export_invalid.html', status=400)

    response = serve_protected_file(export.file.name)
    response['Content-Disposition'] = 'attachment; filename="mis-datos.zip"'
    return response


@ratelimit(key='ip', rate='10/m', block=True)
@login_required
def delete_account(request):
    from ilovevoley.core.email_utils import send_notification_email
    from ilovevoley.core.tenant_utils import build_absolute_url
    from .privacy import (
        blocking_admin_clubs,
        generate_erasure_token,
        is_erased,
    )

    user = request.user
    if is_erased(user):
        return render(request, 'users/delete_account_done.html')

    is_staff_or_superuser = user.is_staff or user.is_superuser
    blocking_clubs = blocking_admin_clubs(user)
    is_blocked = is_staff_or_superuser or bool(blocking_clubs)

    if request.method == 'POST':
        if is_blocked:
            return render(request, 'users/delete_account.html', {
                'is_blocked': is_blocked,
                'is_staff_or_superuser': is_staff_or_superuser,
                'blocking_clubs': blocking_clubs,
            })

        content_choice = request.POST.get('content_choice')
        if content_choice not in ('delete', 'retain'):
            return render(request, 'users/delete_account.html', {
                'is_blocked': is_blocked,
                'is_staff_or_superuser': is_staff_or_superuser,
                'blocking_clubs': blocking_clubs,
                'error': _('Debes elegir qué hacer con tus fotos y vídeos.'),
            })

        if not user.email:
            return render(request, 'users/delete_account.html', {
                'is_blocked': is_blocked,
                'is_staff_or_superuser': is_staff_or_superuser,
                'blocking_clubs': blocking_clubs,
                'error': _(
                    'Esta cuenta no tiene correo. Añádelo en el perfil para poder confirmar el borrado.'
                ),
            })

        token = generate_erasure_token(user, content_choice)
        path = reverse('confirm_account_erasure', args=[token])
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            membership = user.memberships.filter(is_approved=True).select_related('organization').first()
            if membership:
                tenant = membership.organization
        confirm_url = build_absolute_url(path, tenant=tenant, request=request)
        send_notification_email(
            subject=lambda: _('Confirmar el borrado de tu cuenta'),
            template_name='emails/account_erasure_confirm.html',
            context={
                'confirm_url': confirm_url,
                'user': user,
                'content_choice': content_choice,
            },
            recipient_list=[user.email],
        )
        return render(request, 'users/delete_account_email_sent.html')

    return render(request, 'users/delete_account.html', {
        'is_blocked': is_blocked,
        'is_staff_or_superuser': is_staff_or_superuser,
        'blocking_clubs': blocking_clubs,
    })


@ratelimit(key='ip', rate='10/m', block=True)
def confirm_account_erasure(request, token):
    from django.contrib.auth import logout
    from .privacy import (
        ErasureRefused,
        apply_erasure,
        erasure_from_token,
        is_erased,
    )

    token_data = erasure_from_token(token)
    if not token_data:
        return render(request, 'users/delete_account_invalid.html', status=400)

    target_user, content_choice = token_data
    if is_erased(target_user):
        return render(request, 'users/delete_account_done.html')

    if request.method == 'POST':
        try:
            apply_erasure(target_user, content_choice)
        except ErasureRefused as exc:
            return render(request, 'users/delete_account.html', {
                'is_blocked': True,
                'is_staff_or_superuser': exc.code == 'staff',
                'blocking_clubs': exc.clubs,
            })

        if request.user.is_authenticated and request.user.pk == target_user.pk:
            logout(request)

        return render(request, 'users/delete_account_done.html')

    return render(request, 'users/delete_account_confirm.html', {
        'target_user': target_user,
        'content_choice': content_choice,
        'token': token,
    })

