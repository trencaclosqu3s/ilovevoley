# 3.x replaced send_default_pii with data_collection, whose defaults are more
# permissive (user info, HTTP bodies, DB query data...). This is the 2.x
# send_default_pii=False equivalent from Sentry's 2.x -> 3.x migration guide:
# the platform holds minors' data, so nothing personal leaves the server.
_PII_TERMS = ['forwarded', '-ip', 'remote-', 'via', '-user']
PRIVATE_DATA_COLLECTION = {
    'user_info': False,
    'http_bodies': [],
    'graphql': {'document': False, 'variables': False},
    'gen_ai': {'inputs': False, 'outputs': False},
    'mcp': {'inputs': False, 'outputs': False},
    'database_query_data': False,
    'queues': False,
    'stack_frame_variables': {'mode': 'denylist'},
    'http_headers': {'request': {'mode': 'denylist', 'terms': _PII_TERMS}},
    # Stricter than the guide's denylist: 2.x without PII sent no cookies at all.
    'cookies': {'mode': 'off'},
    'url_query_params': {'mode': 'denylist', 'terms': _PII_TERMS},
}


def configure(
    dsn,
    debug,
    traces_sample_rate,
    profile_session_sample_rate=0.0,
    monitor_beat_tasks=True,
    release=None,
    environment='production',
):
    if debug or not dsn:
        return

    try:
        import sentry_sdk
        from sentry_sdk.integrations.django import DjangoIntegration
        from sentry_sdk.integrations.celery import CeleryIntegration
    except ImportError:
        # sentry_sdk not installed, skip initialization
        return

    sentry_sdk.init(
        dsn=dsn,
        integrations=[
            DjangoIntegration(),
            CeleryIntegration(monitor_beat_tasks=monitor_beat_tasks),
        ],
        traces_sample_rate=traces_sample_rate,
        # 3.x removed transaction-based profiling: the rate now samples whole
        # processes (sessions), and "trace" profiles only while a sampled trace runs.
        profile_session_sample_rate=profile_session_sample_rate,
        profile_lifecycle='trace',
        data_collection=PRIVATE_DATA_COLLECTION,
        environment=environment,
        release=release,
    )
