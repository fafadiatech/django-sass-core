"""
Public API for downstream product apps.

Product apps should import ONLY from this module — they must not reach into
invoices, lifecycle, or notification internals.

Function-based views — use the decorator:

    from saas_core.entitlements import require_feature

    @require_feature("time_tracking")
    def my_view(request):
        ...

Class-based views — use the mixin:

    from saas_core.entitlements import RequireFeatureMixin

    class TimesheetView(RequireFeatureMixin, ListView):
        required_feature = "time_tracking"
        ...

Raw context (manual gating):

    from saas_core.entitlements import get_account_context

    ctx = get_account_context(account)
    if ctx["is_active"] and ctx["feature_flags"]["dms"]:
        ...
"""

from functools import wraps

from django.core.exceptions import PermissionDenied

from saas_core.models.account import AccountAddon, SaaSAccount
from saas_core.models.membership import Membership
from saas_core.models.plan import Feature, PlanFeature

# ---------------------------------------------------------------------------
# Core resolution
# ---------------------------------------------------------------------------


def resolve_account_for_user(user) -> SaaSAccount | None:
    """
    Returns the SaaSAccount for *user* via their active Membership.
    Returns None if the user has no active membership.
    """
    membership = (
        Membership.objects.filter(user=user, is_active=True)
        .select_related("account")
        .first()
    )
    return membership.account if membership else None


def get_feature_flags(account: SaaSAccount) -> dict[str, bool]:
    """
    Resolves the full feature flag map for *account*.

    Resolution order:
      1. All known Feature keys → False
      2. PlanFeature rows for the account's current plan
      3. AccountAddon overrides (can enable OR disable per account)
    """
    flags: dict[str, bool] = {
        key: False for key in Feature.objects.values_list("key", flat=True)
    }

    if account.plan_id:
        for pf in PlanFeature.objects.filter(plan=account.plan).select_related(
            "feature"
        ):
            flags[pf.feature.key] = pf.is_enabled

    for addon in AccountAddon.objects.filter(account=account).select_related("feature"):
        flags[addon.feature.key] = addon.is_enabled

    return flags


def get_feature_limits(account: SaaSAccount) -> dict[str, int | None]:
    """
    Returns a dict of feature_key → numeric limit (None = unlimited).
    Only populated for features that have an explicit limit on the plan.
    """
    limits: dict[str, int | None] = {}

    if account.plan_id:
        for pf in PlanFeature.objects.filter(plan=account.plan).select_related(
            "feature"
        ):
            limits[pf.feature.key] = pf.limit

    return limits


def get_account_context(account: SaaSAccount) -> dict:
    """
    Returns a dict with everything a product app needs for gating decisions:

        {
            "account":        <SaaSAccount>,
            "is_active":      bool,
            "feature_flags":  dict[str, bool],
            "feature_limits": dict[str, int | None],
        }
    """
    return {
        "account": account,
        "is_active": account.is_subscription_active(),
        "feature_flags": get_feature_flags(account),
        "feature_limits": get_feature_limits(account),
    }


# ---------------------------------------------------------------------------
# View decorator
# ---------------------------------------------------------------------------


def require_feature(feature_key: str):
    """
    View decorator that enforces subscription activity and feature enablement.

    Assumes the decorated view's ``request`` has a ``saas_account`` attribute
    (set by middleware or a mixin).  Django staff users bypass the check.

    Raises ``PermissionDenied`` (→ 403) if:
      - The account's subscription is not active, OR
      - The feature flag is not enabled for the account.

    Example middleware to attach saas_account:

        class SaaSAccountMiddleware:
            def __init__(self, get_response):
                self.get_response = get_response

            def __call__(self, request):
                if request.user.is_authenticated:
                    request.saas_account = resolve_account_for_user(request.user)
                return self.get_response(request)
    """

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            _check_feature_access(request, feature_key)
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


# ---------------------------------------------------------------------------
# Class-based view mixin
# ---------------------------------------------------------------------------


class RequireFeatureMixin:
    """
    CBV counterpart to ``require_feature``.

    Set ``required_feature`` on the view class (or override
    ``get_required_feature()`` for dynamic resolution).  The check runs in
    ``dispatch()`` before any HTTP-method handler is called.

    Django staff users bypass the check entirely.

    Example:

        class TimesheetView(RequireFeatureMixin, ListView):
            required_feature = "time_tracking"
            ...

        # Dynamic feature key:
        class ReportView(RequireFeatureMixin, DetailView):
            def get_required_feature(self):
                return self.kwargs["report_type"]
    """

    required_feature: str = ""

    def get_required_feature(self) -> str:
        if not self.required_feature:
            raise NotImplementedError(
                f"{self.__class__.__name__} must define `required_feature` "
                "or override `get_required_feature()`."
            )
        return self.required_feature

    def dispatch(self, request, *args, **kwargs):
        _check_feature_access(request, self.get_required_feature())
        return super().dispatch(request, *args, **kwargs)


# ---------------------------------------------------------------------------
# Shared enforcement logic
# ---------------------------------------------------------------------------


def _check_feature_access(request, feature_key: str) -> None:
    """
    Raises ``PermissionDenied`` if the request should not access *feature_key*.
    Used by both ``require_feature`` and ``RequireFeatureMixin``.
    """
    if request.user.is_staff:
        return

    account: SaaSAccount | None = getattr(request, "saas_account", None)
    if account is None:
        raise PermissionDenied("No active SaaS account for this user.")

    if not account.is_subscription_active():
        raise PermissionDenied("Subscription is not active.")

    # Use pre-computed flags from middleware if available, otherwise query now.
    flags = getattr(request, "saas_feature_flags", None) or get_feature_flags(account)
    if not flags.get(feature_key, False):
        raise PermissionDenied(
            f"Feature '{feature_key}' is not enabled for this account."
        )
