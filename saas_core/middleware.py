"""
SaaSAccountMiddleware — attaches tenant context to every authenticated request.

Add to MIDDLEWARE in settings.py (after AuthenticationMiddleware):

    MIDDLEWARE = [
        ...
        "django.contrib.auth.middleware.AuthenticationMiddleware",
        "saas_core.middleware.SaaSAccountMiddleware",
        ...
    ]

Attributes set on ``request``:

    request.saas_account        — SaaSAccount | None
    request.saas_feature_flags  — dict[str, bool]

Both are resolved once per request.  ``require_feature`` and
``RequireFeatureMixin`` read ``request.saas_feature_flags`` directly instead
of issuing a second database query.
"""

from saas_core.entitlements import get_feature_flags, resolve_account_for_user


class SaaSAccountMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.saas_account = None
        request.saas_feature_flags = {}

        if request.user.is_authenticated:
            account = resolve_account_for_user(request.user)
            request.saas_account = account
            request.saas_feature_flags = get_feature_flags(account) if account else {}

        return self.get_response(request)
