"""
Lifecycle configuration knobs.

All values are read from Django settings so operators can override them
without touching this file:

    # settings.py
    SAAS_TRIAL_DAYS = 30
    SAAS_TAX_RATE = Decimal("0.10")
"""

from decimal import Decimal

from django.conf import settings

TRIAL_DAYS: int = getattr(settings, "SAAS_TRIAL_DAYS", 14)
QUARTERLY_DAYS: int = getattr(settings, "SAAS_QUARTERLY_DAYS", 90)
YEARLY_DAYS: int = getattr(settings, "SAAS_YEARLY_DAYS", 365)

# Waiting-activation grace windows — differentiated by account origin.
# Trial accounts get a shorter window; paid accounts get a longer one.
TRIAL_WAITING_DAYS: int = getattr(settings, "SAAS_TRIAL_WAITING_DAYS", 7)
SUBSCRIPTION_WAITING_DAYS: int = getattr(settings, "SAAS_SUBSCRIPTION_WAITING_DAYS", 14)

# Dunning windows — same split.
TRIAL_DUNNING_DAYS: int = getattr(settings, "SAAS_TRIAL_DUNNING_DAYS", 7)
SUBSCRIPTION_DUNNING_DAYS: int = getattr(settings, "SAAS_SUBSCRIPTION_DUNNING_DAYS", 14)

EXPIRING_SOON_DAYS: int = getattr(settings, "SAAS_EXPIRING_SOON_DAYS", 7)
TAX_RATE: Decimal = getattr(settings, "SAAS_TAX_RATE", Decimal("0.18"))
OTP_EXPIRY_MINUTES: int = getattr(settings, "SAAS_OTP_EXPIRY_MINUTES", 10)
