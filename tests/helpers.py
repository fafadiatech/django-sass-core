"""
Shared factory helpers for saas_core tests.

All factories accept keyword overrides so tests can customise only what they
care about.  Each factory returns a saved model instance unless noted.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model

from saas_core.models.account import SaaSAccount
from saas_core.models.billing import Invoice
from saas_core.models.membership import Membership
from saas_core.models.plan import Feature, Plan, PlanFeature

User = get_user_model()

_user_counter = 0


def make_user(username=None, email=None, is_staff=False, password="testpass123"):
    """Create and return a User.  Username/email are auto-incremented if omitted."""
    global _user_counter
    _user_counter += 1
    username = username or f"user{_user_counter}"
    email = email or f"{username}@example.com"
    return User.objects.create_user(
        username=username, email=email, password=password, is_staff=is_staff
    )


def make_plan(
    name=None,
    tier=Plan.Tier.STARTER,
    interval=Plan.Interval.QUARTERLY,
    price_per_seat=Decimal("50.00"),
    is_active=True,
):
    name = name or f"{tier} {interval}"
    plan, _ = Plan.objects.get_or_create(
        tier=tier,
        interval=interval,
        defaults={
            "name": name,
            "price_per_seat": price_per_seat,
            "is_active": is_active,
        },
    )
    return plan


def make_account(
    handle=None,
    display_name=None,
    contact_email=None,
    plan=None,
    status=SaaSAccount.Status.TRIAL,
):
    """Create and return a SaaSAccount."""
    handle = handle or f"acme-{SaaSAccount.objects.count()}"
    display_name = display_name or handle.capitalize()
    contact_email = contact_email or f"admin@{handle}.example.com"
    return SaaSAccount.objects.create(
        handle=handle,
        display_name=display_name,
        contact_email=contact_email,
        plan=plan,
        status=status,
    )


def make_membership(user, account, role=Membership.Role.ADMIN, is_active=True):
    """Create and return a Membership."""
    return Membership.objects.create(
        user=user, account=account, role=role, is_active=is_active
    )


def make_feature(key="time_tracking", name="Time Tracking"):
    """Create and return a Feature (get_or_create to avoid UNIQUE violations)."""
    feature, _ = Feature.objects.get_or_create(key=key, defaults={"name": name})
    return feature


def make_plan_feature(plan, feature, is_enabled=True, limit=None):
    """Create and return a PlanFeature through-model row."""
    pf, _ = PlanFeature.objects.get_or_create(
        plan=plan,
        feature=feature,
        defaults={"is_enabled": is_enabled, "limit": limit},
    )
    return pf


def make_invoice(
    account,
    plan,
    seats=5,
    status=Invoice.Status.OPEN,
    interval=Invoice.Interval.QUARTERLY,
    amount=None,
):
    """Create and return an Invoice."""
    from saas_core import constants

    amount = amount or plan.price_per_seat * Decimal(seats)
    tax_amount = (amount * constants.TAX_RATE).quantize(Decimal("0.01"))
    total_amount = amount + tax_amount
    return Invoice.objects.create(
        account=account,
        plan=plan,
        seats=seats,
        amount=amount,
        tax_amount=tax_amount,
        total_amount=total_amount,
        status=status,
        interval=interval,
    )
