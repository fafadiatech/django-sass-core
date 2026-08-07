"""
DRF authentication integration for django-saas-core.

Django REST Framework authenticates at the *view* level (inside
``APIView.initial()``), which runs after all middleware.  This means
``SaaSAccountMiddleware`` cannot see DRF-authenticated users — its
``request.user.is_authenticated`` check will return False for token/JWT
requests.

This module provides ``SaaSAuthenticationMixin``, a drop-in mixin that wraps
any DRF authentication class and attaches the same ``saas_account`` and
``saas_feature_flags`` attributes that the middleware would have set — but at
the correct moment, immediately after DRF confirms the user's identity.

Usage
-----
Wrap your existing DRF authentication class::

    # project/authentication.py
    from rest_framework_simplejwt.authentication import JWTAuthentication
    from saas_core.authentication import SaaSAuthenticationMixin

    class SaaSJWTAuthentication(SaaSAuthenticationMixin, JWTAuthentication):
        pass

Then register it in settings.py::

    REST_FRAMEWORK = {
        "DEFAULT_AUTHENTICATION_CLASSES": [
            "project.authentication.SaaSJWTAuthentication",
        ],
    }

The mixin works with any DRF authentication backend — TokenAuthentication,
SessionAuthentication, BasicAuthentication, custom backends, etc.

Requires
--------
``djangorestframework`` must be installed.  It is an optional dependency of
``django-saas-core`` (install via ``pip install django-saas-core[drf]``).
"""

try:
    from rest_framework.authentication import BaseAuthentication  # noqa: F401
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "saas_core.authentication requires djangorestframework. "
        "Install it with: pip install django-saas-core[drf]"
    ) from exc

from saas_core.entitlements import get_feature_flags, resolve_account_for_user


class SaaSAuthenticationMixin:
    """
    Mixin for DRF authentication classes that attaches tenant context to the
    request immediately after the user is authenticated.

    Attributes set on the underlying Django ``request`` object:

        request.saas_account        — SaaSAccount | None
        request.saas_feature_flags  — dict[str, bool]

    These mirror exactly what ``SaaSAccountMiddleware`` sets for session-based
    requests, so ``require_feature``, ``RequireFeatureMixin``, and any code
    that reads ``request.saas_account`` works identically in both contexts.
    """

    def authenticate(self, request):
        result = super().authenticate(request)

        if result is not None:
            user, _token = result
            # DRF wraps the Django request; write to the underlying object so
            # that both `request._request.saas_account` (DRF views) and
            # `request.saas_account` (plain Django views / middleware) resolve
            # to the same attribute.
            django_request = getattr(request, "_request", request)
            account = resolve_account_for_user(user)
            django_request.saas_account = account
            django_request.saas_feature_flags = (
                get_feature_flags(account) if account else {}
            )

        return result
