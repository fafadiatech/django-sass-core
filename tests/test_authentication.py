"""
Tests for saas_core.authentication pre-built classes and factory.

Verifies that:
- SaaSTokenAuthentication / SaaSSessionAuthentication / SaaSBasicAuthentication
  set request.saas_account and request.saas_feature_flags after a successful
  authenticate() call.
- When authenticate() returns None, neither attribute is touched.
- make_saas_auth_class produces a class with SaaSAuthenticationMixin in its MRO.
- SaaSJWTAuthentication stub raises ImportError when simplejwt is absent.
"""

import sys
from unittest.mock import MagicMock, patch

from django.test import RequestFactory, TestCase

from saas_core.authentication import (
    SaaSAuthenticationMixin,
    SaaSBasicAuthentication,
    SaaSSessionAuthentication,
    SaaSTokenAuthentication,
    make_saas_auth_class,
)
from tests.helpers import make_account, make_membership, make_plan, make_user


def _make_drf_request(factory):
    """Return a plain Django request wrapped in a minimal DRF-like object."""
    django_request = factory.get("/")
    drf_request = MagicMock()
    drf_request._request = django_request
    return drf_request, django_request


class SaaSTokenAuthenticationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.plan = make_plan()
        self.account = make_account(plan=self.plan)
        self.user = make_user()
        make_membership(self.user, self.account)

    def test_sets_saas_account_on_success(self):
        drf_request, django_request = _make_drf_request(self.factory)
        auth = SaaSTokenAuthentication()
        with patch(
            "rest_framework.authentication.TokenAuthentication.authenticate",
            return_value=(self.user, "tok"),
        ):
            auth.authenticate(drf_request)
        self.assertEqual(django_request.saas_account, self.account)

    def test_sets_feature_flags_on_success(self):
        drf_request, django_request = _make_drf_request(self.factory)
        auth = SaaSTokenAuthentication()
        with patch(
            "rest_framework.authentication.TokenAuthentication.authenticate",
            return_value=(self.user, "tok"),
        ):
            auth.authenticate(drf_request)
        self.assertIsInstance(django_request.saas_feature_flags, dict)

    def test_does_not_set_account_when_none_returned(self):
        drf_request, django_request = _make_drf_request(self.factory)
        auth = SaaSTokenAuthentication()
        with patch(
            "rest_framework.authentication.TokenAuthentication.authenticate",
            return_value=None,
        ):
            auth.authenticate(drf_request)
        self.assertFalse(hasattr(django_request, "saas_account"))


class SaaSSessionAuthenticationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.plan = make_plan()
        self.account = make_account(plan=self.plan)
        self.user = make_user()
        make_membership(self.user, self.account)

    def test_sets_saas_account_on_success(self):
        drf_request, django_request = _make_drf_request(self.factory)
        auth = SaaSSessionAuthentication()
        with patch(
            "rest_framework.authentication.SessionAuthentication.authenticate",
            return_value=(self.user, None),
        ):
            auth.authenticate(drf_request)
        self.assertEqual(django_request.saas_account, self.account)

    def test_sets_feature_flags_on_success(self):
        drf_request, django_request = _make_drf_request(self.factory)
        auth = SaaSSessionAuthentication()
        with patch(
            "rest_framework.authentication.SessionAuthentication.authenticate",
            return_value=(self.user, None),
        ):
            auth.authenticate(drf_request)
        self.assertIsInstance(django_request.saas_feature_flags, dict)


class SaaSBasicAuthenticationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.plan = make_plan()
        self.account = make_account(plan=self.plan)
        self.user = make_user()
        make_membership(self.user, self.account)

    def test_sets_saas_account_on_success(self):
        drf_request, django_request = _make_drf_request(self.factory)
        auth = SaaSBasicAuthentication()
        with patch(
            "rest_framework.authentication.BasicAuthentication.authenticate",
            return_value=(self.user, None),
        ):
            auth.authenticate(drf_request)
        self.assertEqual(django_request.saas_account, self.account)

    def test_sets_feature_flags_on_success(self):
        drf_request, django_request = _make_drf_request(self.factory)
        auth = SaaSBasicAuthentication()
        with patch(
            "rest_framework.authentication.BasicAuthentication.authenticate",
            return_value=(self.user, None),
        ):
            auth.authenticate(drf_request)
        self.assertIsInstance(django_request.saas_feature_flags, dict)


class SaaSAuthenticationMixinNoneTests(TestCase):
    """When the underlying backend returns None, no attributes must be set."""

    def setUp(self):
        self.factory = RequestFactory()

    def test_no_account_attribute_set_when_none(self):
        drf_request, django_request = _make_drf_request(self.factory)
        auth = SaaSTokenAuthentication()
        with patch(
            "rest_framework.authentication.TokenAuthentication.authenticate",
            return_value=None,
        ):
            result = auth.authenticate(drf_request)
        self.assertIsNone(result)
        self.assertFalse(hasattr(django_request, "saas_account"))
        self.assertFalse(hasattr(django_request, "saas_feature_flags"))


class MakeSaaSAuthClassTests(TestCase):
    def test_mixin_in_mro_when_given_class(self):
        from rest_framework.authentication import TokenAuthentication

        cls = make_saas_auth_class(TokenAuthentication)
        self.assertIn(SaaSAuthenticationMixin, cls.__mro__)

    def test_name_contains_backend_name(self):
        from rest_framework.authentication import TokenAuthentication

        cls = make_saas_auth_class(TokenAuthentication)
        self.assertEqual(cls.__name__, "SaaSTokenAuthentication")

    def test_mixin_in_mro_when_given_dotted_string(self):
        cls = make_saas_auth_class(
            "rest_framework.authentication.BasicAuthentication"
        )
        self.assertIn(SaaSAuthenticationMixin, cls.__mro__)

    def test_name_when_given_dotted_string(self):
        cls = make_saas_auth_class(
            "rest_framework.authentication.BasicAuthentication"
        )
        self.assertEqual(cls.__name__, "SaaSBasicAuthentication")


class SaaSJWTAuthenticationStubTests(TestCase):
    """
    When simplejwt is absent, SaaSJWTAuthentication must be a stub that raises
    ImportError with a helpful message on instantiation.

    We simulate the absence of simplejwt by removing it from sys.modules and
    re-importing the authentication module in a fresh import context.
    """

    def test_stub_raises_import_error_when_simplejwt_missing(self):
        # Remove simplejwt from sys.modules to simulate it not being installed,
        # then reload saas_core.authentication to get the stub branch.
        simplejwt_modules = {
            k: v for k, v in sys.modules.items()
            if k.startswith("rest_framework_simplejwt")
        }
        # Only run this test if simplejwt is currently installed; otherwise
        # SaaSJWTAuthentication is already the stub and we just check it raises.
        if not simplejwt_modules:
            # simplejwt not installed — SaaSJWTAuthentication is already the stub
            from saas_core.authentication import SaaSJWTAuthentication
            with self.assertRaises(ImportError) as ctx:
                SaaSJWTAuthentication()
            self.assertIn("django-saas-core[jwt]", str(ctx.exception))
            return

        # simplejwt is installed — patch sys.modules to hide it, reload module
        import importlib
        import saas_core.authentication as auth_module

        with patch.dict(sys.modules, {k: None for k in simplejwt_modules}):
            importlib.reload(auth_module)
            try:
                with self.assertRaises(ImportError) as ctx:
                    auth_module.SaaSJWTAuthentication()
                self.assertIn("django-saas-core[jwt]", str(ctx.exception))
            finally:
                # Always reload to restore the real module state
                importlib.reload(auth_module)
