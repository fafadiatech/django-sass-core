"""
Tests for:
  - get_feature_flags()
  - get_feature_limits()
  - require_feature() decorator
  - RequireFeatureMixin
"""

import datetime
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase
from django.utils import timezone
from django.views.generic import View

from saas_core.entitlements import (
    RequireFeatureMixin,
    get_feature_flags,
    get_feature_limits,
    require_feature,
)
from saas_core.models.account import AccountAddon, SaaSAccount
from tests.helpers import (
    make_account,
    make_feature,
    make_membership,
    make_plan,
    make_plan_feature,
    make_user,
)

# ---------------------------------------------------------------------------
# get_feature_flags
# ---------------------------------------------------------------------------


class GetFeatureFlagsTests(TestCase):
    def test_all_features_false_when_account_has_no_plan(self):
        make_feature(key="project_management", name="Project Management")
        make_feature(key="time_tracking", name="Time Tracking")
        account = make_account(plan=None)

        flags = get_feature_flags(account)

        self.assertFalse(flags.get("project_management"))
        self.assertFalse(flags.get("time_tracking"))

    def test_plan_feature_enabled_sets_flag_true(self):
        plan = make_plan()
        feature = make_feature(key="finance", name="Finance")
        make_plan_feature(plan, feature, is_enabled=True)
        account = make_account(plan=plan)

        flags = get_feature_flags(account)

        self.assertTrue(flags["finance"])

    def test_plan_feature_disabled_sets_flag_false(self):
        plan = make_plan()
        feature = make_feature(key="dms", name="DMS")
        make_plan_feature(plan, feature, is_enabled=False)
        account = make_account(plan=plan)

        flags = get_feature_flags(account)

        self.assertFalse(flags["dms"])

    def test_addon_enabled_overrides_plan_disabled(self):
        plan = make_plan()
        feature = make_feature(key="dms", name="DMS")
        make_plan_feature(plan, feature, is_enabled=False)
        account = make_account(plan=plan)
        AccountAddon.objects.create(account=account, feature=feature, is_enabled=True)

        flags = get_feature_flags(account)

        self.assertTrue(flags["dms"])

    def test_addon_disabled_overrides_plan_enabled(self):
        plan = make_plan()
        feature = make_feature(key="finance", name="Finance")
        make_plan_feature(plan, feature, is_enabled=True)
        account = make_account(plan=plan)
        AccountAddon.objects.create(account=account, feature=feature, is_enabled=False)

        flags = get_feature_flags(account)

        self.assertFalse(flags["finance"])


# ---------------------------------------------------------------------------
# get_feature_limits
# ---------------------------------------------------------------------------


class GetFeatureLimitsTests(TestCase):
    def test_returns_limit_from_plan_feature(self):
        plan = make_plan()
        feature = make_feature(key="projects", name="Projects")
        make_plan_feature(plan, feature, is_enabled=True, limit=5)
        account = make_account(plan=plan)

        limits = get_feature_limits(account)

        self.assertEqual(limits["projects"], 5)

    def test_returns_none_for_unlimited_feature(self):
        plan = make_plan()
        feature = make_feature(key="reports", name="Reports")
        make_plan_feature(plan, feature, is_enabled=True, limit=None)
        account = make_account(plan=plan)

        limits = get_feature_limits(account)

        self.assertIsNone(limits["reports"])


# ---------------------------------------------------------------------------
# require_feature decorator
# ---------------------------------------------------------------------------


class RequireFeatureDecoratorTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.plan = make_plan()
        self.feature = make_feature(key="time_tracking", name="Time Tracking")
        make_plan_feature(self.plan, self.feature, is_enabled=True)

        self.account = make_account(plan=self.plan, status=SaaSAccount.Status.TRIAL)
        self.account.trial_end = timezone.now().date() + datetime.timedelta(days=10)
        self.account.save()

        self.user = make_user()
        make_membership(self.user, self.account)

    def _make_request(self, saas_account=None, saas_feature_flags=None, user=None):
        request = self.factory.get("/")
        request.user = user or self.user
        request.saas_account = saas_account
        if saas_feature_flags is not None:
            request.saas_feature_flags = saas_feature_flags
        return request

    def test_passes_when_subscription_active_and_flag_true(self):
        called = []

        @require_feature("time_tracking")
        def view(request):
            called.append(True)
            return "ok"

        request = self._make_request(
            saas_account=self.account,
            saas_feature_flags={"time_tracking": True},
        )
        result = view(request)
        self.assertEqual(result, "ok")
        self.assertTrue(called)

    def test_raises_permission_denied_when_no_saas_account(self):
        @require_feature("time_tracking")
        def view(request):
            pass

        request = self._make_request(saas_account=None, saas_feature_flags={})
        with self.assertRaises(PermissionDenied):
            view(request)

    def test_raises_permission_denied_when_subscription_inactive(self):
        @require_feature("time_tracking")
        def view(request):
            pass

        self.account.status = SaaSAccount.Status.WAITING_ACTIVATION
        self.account.save()

        request = self._make_request(
            saas_account=self.account,
            saas_feature_flags={"time_tracking": True},
        )
        with self.assertRaises(PermissionDenied):
            view(request)

    def test_raises_permission_denied_when_flag_false(self):
        @require_feature("time_tracking")
        def view(request):
            pass

        request = self._make_request(
            saas_account=self.account,
            saas_feature_flags={"time_tracking": False},
        )
        with self.assertRaises(PermissionDenied):
            view(request)

    def test_staff_user_bypasses_all_checks(self):
        called = []

        @require_feature("time_tracking")
        def view(request):
            called.append(True)
            return "ok"

        staff = make_user(is_staff=True)
        request = self.factory.get("/")
        request.user = staff
        # Deliberately set no account and no flags
        request.saas_account = None
        request.saas_feature_flags = {}

        result = view(request)
        self.assertEqual(result, "ok")
        self.assertTrue(called)

    def test_uses_precomputed_flags_without_calling_get_feature_flags(self):
        """When request.saas_feature_flags is set, get_feature_flags must not be called."""

        @require_feature("time_tracking")
        def view(request):
            return "ok"

        request = self._make_request(
            saas_account=self.account,
            saas_feature_flags={"time_tracking": True},
        )

        with patch("saas_core.entitlements.get_feature_flags") as mock_gff:
            view(request)
            mock_gff.assert_not_called()


# ---------------------------------------------------------------------------
# RequireFeatureMixin
# ---------------------------------------------------------------------------


class RequireFeatureMixinTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.plan = make_plan(tier="growth", interval="yearly")
        self.feature = make_feature(key="finance", name="Finance")
        make_plan_feature(self.plan, self.feature, is_enabled=True)

        self.account = make_account(plan=self.plan, status=SaaSAccount.Status.TRIAL)
        self.account.trial_end = timezone.now().date() + datetime.timedelta(days=5)
        self.account.save()

        self.user = make_user()
        make_membership(self.user, self.account)

    def _dispatch(self, view_class, request):
        view = view_class.as_view()
        return view(request)

    def _request(self, saas_account=None, flags=None, user=None):
        request = self.factory.get("/")
        request.user = user or self.user
        request.saas_account = saas_account
        request.saas_feature_flags = flags if flags is not None else {}
        return request

    def test_passes_when_active_and_flag_true(self):
        class FinanceView(RequireFeatureMixin, View):
            required_feature = "finance"

            def get(self, request, *args, **kwargs):
                from django.http import HttpResponse

                return HttpResponse("ok")

        request = self._request(
            saas_account=self.account,
            flags={"finance": True},
        )
        response = self._dispatch(FinanceView, request)
        self.assertEqual(response.status_code, 200)

    def test_raises_permission_denied_when_flag_false(self):
        class FinanceView(RequireFeatureMixin, View):
            required_feature = "finance"

            def get(self, request, *args, **kwargs):
                from django.http import HttpResponse

                return HttpResponse("ok")

        request = self._request(
            saas_account=self.account,
            flags={"finance": False},
        )
        with self.assertRaises(PermissionDenied):
            self._dispatch(FinanceView, request)

    def test_get_required_feature_raises_not_implemented_when_empty(self):
        class BadView(RequireFeatureMixin, View):
            required_feature = ""  # not set

        view_instance = BadView()
        with self.assertRaises(NotImplementedError):
            view_instance.get_required_feature()

    def test_dynamic_get_required_feature_override_is_respected(self):
        class DynamicView(RequireFeatureMixin, View):
            def get_required_feature(self):
                return "finance"

            def get(self, request, *args, **kwargs):
                from django.http import HttpResponse

                return HttpResponse("ok")

        request = self._request(
            saas_account=self.account,
            flags={"finance": True},
        )
        response = self._dispatch(DynamicView, request)
        self.assertEqual(response.status_code, 200)

    def test_staff_user_bypasses_mixin_check(self):
        class FinanceView(RequireFeatureMixin, View):
            required_feature = "finance"

            def get(self, request, *args, **kwargs):
                from django.http import HttpResponse

                return HttpResponse("ok")

        staff = make_user(is_staff=True)
        request = self.factory.get("/")
        request.user = staff
        request.saas_account = None
        request.saas_feature_flags = {}

        response = self._dispatch(FinanceView, request)
        self.assertEqual(response.status_code, 200)
