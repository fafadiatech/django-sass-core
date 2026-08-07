"""
Tests for SaaSAccountMiddleware.

Verifies that request.saas_account and request.saas_feature_flags are set
correctly for authenticated/unauthenticated users.
"""

from unittest.mock import MagicMock

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase

from saas_core.middleware import SaaSAccountMiddleware
from tests.helpers import make_account, make_membership, make_plan, make_user


def _make_response():
    response = MagicMock()
    response.status_code = 200
    return response


def _get_response_stub(response=None):
    """Returns a callable that acts as the inner Django view / next middleware."""
    _response = response or _make_response()
    return lambda request: _response


class SaaSAccountMiddlewareTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def _middleware(self, response=None):
        return SaaSAccountMiddleware(_get_response_stub(response))

    # ------------------------------------------------------------------
    # Authenticated user with an active membership
    # ------------------------------------------------------------------

    def test_sets_saas_account_for_authenticated_user_with_membership(self):
        plan = make_plan()
        account = make_account(plan=plan)
        user = make_user()
        make_membership(user, account)

        request = self.factory.get("/")
        request.user = user

        mw = self._middleware()
        mw(request)

        self.assertEqual(request.saas_account, account)

    def test_sets_feature_flags_for_authenticated_user_with_membership(self):
        plan = make_plan()
        account = make_account(plan=plan)
        user = make_user()
        make_membership(user, account)

        request = self.factory.get("/")
        request.user = user

        mw = self._middleware()
        mw(request)

        # flags is a dict (may be empty if no features configured, but must be a dict)
        self.assertIsInstance(request.saas_feature_flags, dict)

    # ------------------------------------------------------------------
    # Authenticated user with no membership
    # ------------------------------------------------------------------

    def test_saas_account_is_none_when_no_membership(self):
        user = make_user()

        request = self.factory.get("/")
        request.user = user

        mw = self._middleware()
        mw(request)

        self.assertIsNone(request.saas_account)

    def test_feature_flags_empty_when_no_membership(self):
        user = make_user()

        request = self.factory.get("/")
        request.user = user

        mw = self._middleware()
        mw(request)

        self.assertEqual(request.saas_feature_flags, {})

    # ------------------------------------------------------------------
    # Anonymous user
    # ------------------------------------------------------------------

    def test_saas_account_is_none_for_anonymous_user(self):
        request = self.factory.get("/")
        request.user = AnonymousUser()

        mw = self._middleware()
        mw(request)

        self.assertIsNone(request.saas_account)

    def test_feature_flags_empty_for_anonymous_user(self):
        request = self.factory.get("/")
        request.user = AnonymousUser()

        mw = self._middleware()
        mw(request)

        self.assertEqual(request.saas_feature_flags, {})

    # ------------------------------------------------------------------
    # Response passthrough
    # ------------------------------------------------------------------

    def test_returns_response_from_get_response(self):
        expected = _make_response()
        user = make_user()

        request = self.factory.get("/")
        request.user = user

        mw = self._middleware(response=expected)
        response = mw(request)

        self.assertIs(response, expected)
