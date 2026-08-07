"""
DRF authentication integration for django-saas-core.

Django REST Framework authenticates at the *view* level (inside
``APIView.initial()``), which runs after all middleware.  This means
``SaaSAccountMiddleware`` cannot see DRF-authenticated users — its
``request.user.is_authenticated`` check will return False for token/JWT
requests.

This module provides ready-to-use authentication classes that wrap common DRF
backends and attach the same ``saas_account`` and ``saas_feature_flags``
attributes that the middleware would have set — but at the correct moment,
immediately after DRF confirms the user's identity.

Quick start
-----------
Point ``DEFAULT_AUTHENTICATION_CLASSES`` at the class matching your backend —
no extra file needed::

    # settings.py
    REST_FRAMEWORK = {
        "DEFAULT_AUTHENTICATION_CLASSES": [
            "saas_core.authentication.SaaSTokenAuthentication",   # DRF token
            # "saas_core.authentication.SaaSSessionAuthentication",  # session
            # "saas_core.authentication.SaaSJWTAuthentication",      # JWT
        ],
    }

Install the matching extras::

    pip install django-saas-core[drf]   # token / session / basic
    pip install django-saas-core[jwt]   # JWT (includes drf)

Custom or third-party backends
-------------------------------
Use ``make_saas_auth_class`` to wrap any DRF backend in one line::

    # settings.py
    from knox.auth import TokenAuthentication as KnoxAuth
    from saas_core.authentication import make_saas_auth_class

    SaaSKnoxAuthentication = make_saas_auth_class(KnoxAuth)

    REST_FRAMEWORK = {
        "DEFAULT_AUTHENTICATION_CLASSES": [SaaSKnoxAuthentication],
    }

Advanced: manual mixin
-----------------------
If you prefer to compose explicitly, ``SaaSAuthenticationMixin`` is still
available for any DRF backend::

    # yourproject/authentication.py
    from rest_framework_simplejwt.authentication import JWTAuthentication
    from saas_core.authentication import SaaSAuthenticationMixin

    class SaaSJWTAuthentication(SaaSAuthenticationMixin, JWTAuthentication):
        pass

Requires
--------
``djangorestframework`` must be installed.  It is an optional dependency of
``django-saas-core`` (install via ``pip install django-saas-core[drf]``).
"""

__all__ = [
    "SaaSAuthenticationMixin",
    "SaaSTokenAuthentication",
    "SaaSSessionAuthentication",
    "SaaSBasicAuthentication",
    "SaaSJWTAuthentication",
    "make_saas_auth_class",
]

try:
    from rest_framework.authentication import (
        BaseAuthentication,  # noqa: F401
        BasicAuthentication,
        SessionAuthentication,
        TokenAuthentication,
    )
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


# ---------------------------------------------------------------------------
# Pre-built classes for the three core DRF authentication backends
# (require pip install django-saas-core[drf])
# ---------------------------------------------------------------------------

class SaaSTokenAuthentication(SaaSAuthenticationMixin, TokenAuthentication):
    """Drop-in replacement for TokenAuthentication with SaaS tenant context."""


class SaaSSessionAuthentication(SaaSAuthenticationMixin, SessionAuthentication):
    """Drop-in replacement for SessionAuthentication with SaaS tenant context."""


class SaaSBasicAuthentication(SaaSAuthenticationMixin, BasicAuthentication):
    """Drop-in replacement for BasicAuthentication with SaaS tenant context."""


# ---------------------------------------------------------------------------
# JWT — separate optional dependency (pip install django-saas-core[jwt])
# ---------------------------------------------------------------------------

try:
    from rest_framework_simplejwt.authentication import (
        JWTAuthentication as _JWTAuthentication,
    )

    class SaaSJWTAuthentication(SaaSAuthenticationMixin, _JWTAuthentication):
        """
        Drop-in replacement for JWTAuthentication with SaaS tenant context.

        Requires: pip install django-saas-core[jwt]
        """

except ImportError:
    class SaaSJWTAuthentication:  # type: ignore[no-redef]
        """
        Stub — djangorestframework-simplejwt is not installed.

        Install it with: pip install django-saas-core[jwt]
        """

        def __init__(self, *args, **kwargs):
            raise ImportError(
                "SaaSJWTAuthentication requires djangorestframework-simplejwt. "
                "Install it with: pip install django-saas-core[jwt]"
            )


# ---------------------------------------------------------------------------
# Factory for custom / third-party backends
# ---------------------------------------------------------------------------

def make_saas_auth_class(backend):
    """
    Return a new SaaS-aware authentication class wrapping *backend*.

    *backend* may be:

    - A DRF authentication class (e.g. ``JWTAuthentication``)
    - A dotted import path string (e.g.
      ``"rest_framework.authentication.TokenAuthentication"``)

    The returned class inherits from ``SaaSAuthenticationMixin`` and *backend*,
    equivalent to::

        class SaaSMyBackend(SaaSAuthenticationMixin, MyBackend):
            pass

    Usage::

        from knox.auth import TokenAuthentication as KnoxAuth
        from saas_core.authentication import make_saas_auth_class

        SaaSKnoxAuthentication = make_saas_auth_class(KnoxAuth)

        REST_FRAMEWORK = {
            "DEFAULT_AUTHENTICATION_CLASSES": [SaaSKnoxAuthentication],
        }

    Note: assign the result to a module-level name before passing it to DRF —
    DRF expects a class object or a dotted import string, not a factory call.
    """
    if isinstance(backend, str):
        from django.utils.module_loading import import_string
        backend = import_string(backend)
    return type(
        f"SaaS{backend.__name__}",
        (SaaSAuthenticationMixin, backend),
        {"__module__": __name__},
    )
