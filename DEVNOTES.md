# DEVNOTES — django-saas-core

Technical reference for contributors and platform engineers.

---

## Domain overview

```mermaid
flowchart LR
  User --> Membership
  Membership --> SaaSAccount
  SaaSAccount --> Plan
  Plan --> Features
  SaaSAccount --> Invoices
  SaaSAccount --> SubscriptionLog
  SaaSAccount --> Usage
  BillingLifecycle --> SaaSAccount
  BillingLifecycle --> LifecycleEmails
```

---

## Project layout

```
django-saas-core/
├── config/                              # Dev Django project
│   ├── settings.py                      # SQLite + console email defaults
│   ├── urls.py
│   └── wsgi.py
├── saas_core/                           # Installable app
│   ├── apps.py
│   ├── authentication.py                # SaaSAuthenticationMixin — DRF integration (optional)
│   ├── constants.py                     # Lifecycle knobs (settings-overridable)
│   ├── entitlements.py                  # PUBLIC API for product apps
│   ├── lifecycle.py                     # BillingManager — state-machine
│   ├── managers.py                      # TenantManager / TenantQuerySet
│   ├── middleware.py                    # SaaSAccountMiddleware
│   ├── notifications.py                 # NotificationManager — email sending
│   ├── models/
│   │   ├── base.py                      # TenantModel — abstract base for tenant models
│   │   ├── plan.py                      # Feature, Plan, PlanFeature
│   │   ├── account.py                   # SaaSAccount, AccountAddon
│   │   ├── membership.py                # Membership
│   │   ├── billing.py                   # Invoice, SubscriptionLog
│   │   └── usage.py                     # UsageRecord
│   ├── otp/                             # Sub-app — own migrations
│   │   └── models.py                    # EmailOTP
│   ├── admin/
│   │   ├── account_admin.py
│   │   ├── plan_admin.py
│   │   └── billing_admin.py
│   ├── management/commands/
│   │   └── run_billing_lifecycle.py
│   ├── templates/saas_core/emails/      # Plain-text email templates
│   │   ├── trial_started.txt
│   │   ├── trial_expiring.txt
│   │   ├── trial_expired.txt
│   │   ├── subscription_purchased.txt
│   │   ├── subscription_expired.txt
│   │   ├── expiring_soon.txt
│   │   ├── dunning_notice.txt
│   │   ├── account_terminated.txt
│   │   ├── termination_approval.txt
│   │   └── otp_verification.txt
│   └── fixtures/
│       └── initial_plans.json
├── manage.py
├── requirements.txt
└── setup.py
```

---

## Models

### `Feature` — `saas_core/models/plan.py`

| Field | Type | Notes |
|---|---|---|
| `key` | SlugField, unique | e.g. `time_tracking`, `dms` — used as the flag key |
| `name` | CharField | Display label |
| `description` | TextField, blank | |

### `Plan` — `saas_core/models/plan.py`

| Field | Type | Notes |
|---|---|---|
| `name` | CharField | e.g. "Growth Yearly" |
| `tier` | CharField choices | `starter` / `growth` / `enterprise` |
| `interval` | CharField choices | `quarterly` / `yearly` |
| `price_per_seat` | DecimalField | Base per-seat price |
| `is_active` | BooleanField | Soft-disable retired plans |
| `features` | M2M via PlanFeature | |

Unique together: `(tier, interval)`.

### `PlanFeature` — through model

| Field | Type | Notes |
|---|---|---|
| `plan` | FK Plan | |
| `feature` | FK Feature | |
| `is_enabled` | BooleanField | Whether the feature is on for this plan |
| `limit` | PositiveIntegerField, null | `None` = unlimited |

### `SaaSAccount` — `saas_core/models/account.py`

| Field | Type | Notes |
|---|---|---|
| `handle` | SlugField, unique | Tenant identity (chosen at signup) |
| `display_name` | CharField | |
| `status` | CharField choices | See lifecycle states below |
| `plan` | FK Plan, null | Null until first activation |
| `trial_start` / `trial_end` | DateField, null | |
| `period_start` / `period_end` | DateField, null | Active subscription window |
| `seat_limit` | PositiveIntegerField | Updated on activation |
| `contact_email` | EmailField | Fallback lifecycle email recipient |
| `timezone` | CharField | Default `UTC` |
| `created_at` | DateTimeField auto | |

**Key methods:**

```python
account.is_subscription_active() -> bool
# True when status=TRIAL with trial_end >= today,
# or status=ACTIVE with period_end >= today.

account.seats_in_use  # property — count of active Memberships
account.get_admin_emails() -> list[str]
# Admin-role member emails; falls back to contact_email.
```

**Status choices:** `trial`, `active`, `waiting_activation`, `dunning`, `terminated`

### `AccountAddon` — `saas_core/models/account.py`

Per-account feature overrides (enable or disable a feature regardless of plan).

| Field | Type |
|---|---|
| `account` | FK SaaSAccount |
| `feature` | FK Feature |
| `is_enabled` | BooleanField |

Unique together: `(account, feature)`.

### `Membership` — `saas_core/models/membership.py`

| Field | Type | Notes |
|---|---|---|
| `user` | FK `AUTH_USER_MODEL` | |
| `account` | FK SaaSAccount | |
| `role` | CharField choices | `admin` / `member` |
| `is_active` | BooleanField | |
| `joined_at` | DateTimeField auto | |

Unique together: `(user, account)`. One active membership per user is the product assumption.

### `Invoice` — `saas_core/models/billing.py`

| Field | Type | Notes |
|---|---|---|
| `account` | FK SaaSAccount | |
| `plan` | FK Plan, null | Snapshot at creation time |
| `seats` | PositiveIntegerField | |
| `amount` | DecimalField | `seats × plan.price_per_seat` |
| `tax_amount` | DecimalField | Computed at creation using `SAAS_TAX_RATE` |
| `total_amount` | DecimalField | `amount + tax_amount` |
| `status` | CharField choices | `draft` / `open` / `paid` / `cancelled` / `bad_debt` |
| `interval` | CharField choices | `quarterly` / `yearly` |
| `period_start` / `period_end` | DateField, null | Set when paid |
| `notes` | TextField, blank | |
| `created_at` | DateTimeField auto | |
| `paid_at` | DateTimeField, null | Set when marked paid |

### `SubscriptionLog` — `saas_core/models/billing.py`

Append-only. **Never update rows.** Used for audit trail and email deduplication.

| Field | Type |
|---|---|
| `account` | FK SaaSAccount |
| `action` | CharField choices |
| `note` | TextField, blank |
| `created_at` | DateTimeField auto |

**Action choices:**

| Value | Meaning |
|---|---|
| `trial_started` | Account entered trial |
| `invoice_created` | Open invoice raised |
| `invoice_paid` | Invoice marked paid |
| `activated` | Subscription set to ACTIVE |
| `waiting_activation` | Entered waiting state |
| `dunning_started` | Entered dunning |
| `terminated` | Account terminated |
| `email_trial_started` | Dedup marker |
| `email_trial_expiring` | Dedup marker |
| `email_trial_expired` | Dedup marker |
| `email_purchased` | Dedup marker |
| `email_expiring_soon` | Dedup marker |
| `email_dunning` | Dedup marker |
| `email_terminated` | Dedup marker |
| `email_termination_approval` | Dedup marker (to operators) |

### `UsageRecord` — `saas_core/models/usage.py`

Optional metering. Product apps write current usage here; they read the limit from `get_account_context()["feature_limits"]` and enforce quotas themselves.

### `EmailOTP` — `saas_core/otp/models.py`

| Field | Type |
|---|---|
| `email` | EmailField |
| `code` | CharField(6), auto-generated |
| `is_used` | BooleanField |
| `expires_at` | DateTimeField (now + `OTP_EXPIRY_MINUTES`) |
| `created_at` | DateTimeField auto |

```python
otp = EmailOTP.objects.create(email="user@example.com")
# otp.code is auto-generated
otp.is_valid()          # bool
otp.verify("123456")    # bool — marks used on success
```

---

## `constants.py` — lifecycle knobs

All read from Django settings; defaults shown:

```python
SAAS_TRIAL_DAYS               = 14
SAAS_QUARTERLY_DAYS           = 90
SAAS_YEARLY_DAYS              = 365
SAAS_TRIAL_WAITING_DAYS       = 7    # grace (trial origin) before dunning
SAAS_SUBSCRIPTION_WAITING_DAYS = 14  # grace (paid origin) before dunning
SAAS_TRIAL_DUNNING_DAYS       = 7    # dunning (trial origin) before termination
SAAS_SUBSCRIPTION_DUNNING_DAYS = 14  # dunning (paid origin) before termination
SAAS_EXPIRING_SOON_DAYS       = 7    # days before expiry to send reminder
SAAS_TAX_RATE                 = Decimal("0.18")   # GST-style rate
SAAS_OTP_EXPIRY_MINUTES       = 10
```

Override in your `settings.py`:

```python
SAAS_TRIAL_DAYS = 30
SAAS_TAX_RATE = Decimal("0.10")
```

---

## Subscription lifecycle

```mermaid
stateDiagram-v2
  [*] --> Trial: signup
  Trial --> WaitingActivation: trial ends unpaid
  Trial --> Active: paid invoice activates
  Active --> WaitingActivation: period ends unpaid
  WaitingActivation --> Active: paid invoice activates
  WaitingActivation --> Dunning: grace exhausted
  Dunning --> Active: paid invoice activates
  Dunning --> Terminated: final window exhausted
  Active --> Terminated: operator terminate
  Terminated --> [*]
```

## `lifecycle.py` — `BillingManager`

All methods are **idempotent** — calling them on an account already in the target state is a no-op.

```python
from saas_core.lifecycle import BillingManager
billing = BillingManager()
```

| Method | Triggered by | Effect |
|---|---|---|
| `start_trial(account, plan)` | Signup | Sets TRIAL, writes trial dates, logs, emails |
| `create_subscription_invoice(account, plan, seats)` | Tenant requests a plan | Creates OPEN Invoice, logs `INVOICE_CREATED` |
| `activate_from_invoice(invoice)` | Operator marks invoice Paid | Sets ACTIVE, extends period (renewal-aware), logs, emails |
| `move_to_waiting_activation(account)` | Daily runner | Sets WAITING_ACTIVATION, logs, emails (trial vs paid email) |
| `start_dunning(account)` | Daily runner | Sets DUNNING, logs, emails |
| `terminate(account, reason="")` | Daily runner / operator | Sets TERMINATED, emails admins + operators |
| `advance_account(account, today)` | Daily runner loop | Orchestrates all of the above; returns action strings |
| `run(today=None)` | Management command | Iterates all non-terminated accounts; returns all action strings |

**Waiting / dunning windows are split by account origin:**

| Origin | Waiting window | Dunning window |
|---|---|---|
| Trial (never paid) | `SAAS_TRIAL_WAITING_DAYS` (7d) | `SAAS_TRIAL_DUNNING_DAYS` (7d) |
| Paid subscription | `SAAS_SUBSCRIPTION_WAITING_DAYS` (14d) | `SAAS_SUBSCRIPTION_DUNNING_DAYS` (14d) |

Origin is inferred from `account.period_end` — `None` means the account has never had a paid activation.

**Renewal extension:** `activate_from_invoice` extends from the existing `period_end` (not today) when the account is ACTIVE with time still remaining, so early renewals are rewarded not penalised.

---

## `notifications.py` — `NotificationManager`

```python
from saas_core.notifications import NotificationManager
nm = NotificationManager()
```

Each method maps to one lifecycle event.  All methods (except `send_otp`) deduplicate via `SubscriptionLog` and return `True` if the email was sent or `False` if skipped.

| Method | Event | Dedup? |
|---|---|---|
| `send_otp(email, code)` | Signup OTP | No |
| `send_trial_started(account)` | Trial started | Yes |
| `send_trial_expiring(account)` | Trial ending soon | Yes |
| `send_trial_expired(account)` | Trial ended unpaid | Yes |
| `send_subscription_purchased(account)` | Invoice activated | Yes |
| `send_expiring_soon(account)` | Subscription ending soon | Yes |
| `send_subscription_expired(account)` | Paid subscription ended unpaid | Yes |
| `send_dunning_notice(account)` | Entered dunning | Yes |
| `send_account_terminated(account)` | Account terminated (tenant) | Yes |
| `send_termination_approval_requested(account, operator_emails)` | Account terminated (operators) | Yes |

### Email templates

Templates live in `saas_core/templates/saas_core/emails/<event>.txt` and are standard Django templates rendered via `render_to_string`.

**File format — subject and body in one file:**

```
{subject line — rendered as a single line}

{body — everything after the first blank line}
```

Concrete example (`trial_started.txt`):

```
Welcome to {{ account.display_name }} — your trial has started

Hi,

Your 14-day trial for {{ account.display_name }} is now active and runs
until {{ account.trial_end }}.

Explore freely, and reach out if you need any help getting started.

— The Platform Team
```

`NotificationManager._render()` splits the rendered output on the first newline to extract subject and body separately before passing them to `send_mail`.

**Available template context variables by method:**

| Method | Context passed to template |
|---|---|
| All account emails | `account` — the full `SaaSAccount` instance |
| `send_otp` | `code`, `expiry_minutes` |

Since `account` is a Django model instance, templates can traverse any related field — e.g. `{{ account.plan.name }}`, `{{ account.period_end }}`, `{{ account.contact_email }}`.

**Overriding a template in a downstream app:**

Because Django's template loader checks app `templates/` directories in `INSTALLED_APPS` order, place a file at the same relative path in your product app to override any template without touching `saas_core`:

```
myapp/
└── templates/
    └── saas_core/
        └── emails/
            └── trial_started.txt   ← overrides saas_core's version
```

Ensure your app appears before `saas_core` in `INSTALLED_APPS`.

**To add a new email type:**

1. Add `<event>.txt` in `saas_core/templates/saas_core/emails/`.
2. Add an `EMAIL_*` choice to `SubscriptionLog.Action`.
3. Add a named method on `NotificationManager` that calls `self._send(account, Action.EMAIL_YOUR_EVENT, "<event>", {"account": account})`.
4. Call it from the appropriate `BillingManager` method.

---

## `models/base.py` — `TenantModel`

Abstract base class for all product models that belong to a tenant.

```python
from saas_core.models import TenantModel

class Todo(TenantModel):
    title = models.CharField(max_length=255)
    done  = models.BooleanField(default=False)
```

| Contribution | Detail |
|---|---|
| `account` FK | `ForeignKey(SaaSAccount, on_delete=CASCADE, related_name="%(class)s_set")` |
| `objects` | `TenantManager` — provides `.for_account(account)` |

### `related_name` interpolation

The `%(class)s` placeholder is substituted with the lowercased concrete class
name at definition time, so each subclass gets a unique reverse accessor on
`SaaSAccount` with no clashes:

| Subclass | Reverse accessor |
|---|---|
| `Todo` | `account.todo_set` |
| `Project` | `account.project_set` |

To use a custom name, override the `account` field in the subclass and set
`related_name` explicitly.

### When to use `TenantModel` vs `models.Model`

Use `TenantModel` for every model that holds data owned by a single tenant.
Use plain `models.Model` for platform-wide models (e.g. `Feature`, `Plan`)
that are not scoped to any account.

---

## `entitlements.py` — public API

The **only** module product apps should import from.

```python
from saas_core.entitlements import (
    resolve_account_for_user,   # (user) -> SaaSAccount | None
    get_feature_flags,          # (account) -> dict[str, bool]
    get_feature_limits,         # (account) -> dict[str, int | None]
    get_account_context,        # (account) -> full context dict
    require_feature,            # view decorator
)
```

### Feature flag resolution order

1. All `Feature` keys → `False`
2. `PlanFeature` rows for `account.plan` (enabled/disabled per plan)
3. `AccountAddon` rows (per-account overrides — can enable or disable)

### `require_feature` decorator

Assumes `request.saas_account` is set (e.g. by middleware). Django `is_staff` users bypass all checks.

Raises `PermissionDenied` (HTTP 403) when:
- Subscription is not active, **or**
- Feature flag is `False` for the account.

**Shipped middleware** (`saas_core.middleware.SaaSAccountMiddleware`):

Add it after `AuthenticationMiddleware` in `settings.py`:

```python
MIDDLEWARE = [
    ...
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "saas_core.middleware.SaaSAccountMiddleware",
    ...
]
```

The middleware sets two attributes on every authenticated request:

| Attribute | Type | Value |
|---|---|---|
| `request.saas_account` | `SaaSAccount \| None` | Resolved via active `Membership` |
| `request.saas_feature_flags` | `dict[str, bool]` | Full flag map, computed once per request |

`_check_feature_access` (used by both `require_feature` and `RequireFeatureMixin`) reads `request.saas_feature_flags` directly when present, avoiding a second database query per gated view.

---

## `authentication.py` — DRF integration

**Why the middleware alone is not enough for DRF**

Django REST Framework authenticates at the *view* level — inside `APIView.initial()` — which runs after all middleware.  When `SaaSAccountMiddleware.__call__` executes, DRF-authenticated requests (JWT, token, etc.) have not been authenticated yet, so `request.user.is_authenticated` is `False` and `saas_account` is never resolved.

**Solution: `SaaSAuthenticationMixin`**

`saas_core.authentication` ships a mixin that wraps any DRF authentication class and attaches the tenant context immediately after DRF confirms the user's identity.

```python
# yourproject/authentication.py
from rest_framework_simplejwt.authentication import JWTAuthentication
from saas_core.authentication import SaaSAuthenticationMixin

class SaaSJWTAuthentication(SaaSAuthenticationMixin, JWTAuthentication):
    pass
```

```python
# settings.py
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "yourproject.authentication.SaaSJWTAuthentication",
    ],
}
```

The mixin overrides `authenticate(request)`, calls `super().authenticate()` (the real backend), and on success resolves `saas_account` and `saas_feature_flags` onto `request._request` (the underlying Django request object).  All existing entitlement helpers (`require_feature`, `RequireFeatureMixin`, direct `request.saas_account` reads) work unchanged.

**Multiple authentication backends**

Wrap each backend you use:

```python
from rest_framework.authentication import TokenAuthentication, SessionAuthentication
from saas_core.authentication import SaaSAuthenticationMixin

class SaaSTokenAuthentication(SaaSAuthenticationMixin, TokenAuthentication):
    pass

class SaaSSessionAuthentication(SaaSAuthenticationMixin, SessionAuthentication):
    pass
```

**Installation**

`djangorestframework` is an optional dependency.  Install it alongside `django-saas-core`:

```bash
pip install django-saas-core[drf]
```

Or pin it manually in `requirements.txt`:

```
django-saas-core
djangorestframework>=3.14
```

Importing `saas_core.authentication` without `djangorestframework` installed raises an `ImportError` with an actionable message.

---

## Admin site

### Platform operator views

| Admin class | File | Notes |
|---|---|---|
| `SaaSAccountAdmin` | `account_admin.py` | Inlines: Memberships, AccountAddons; shows `seats_in_use` |
| `MembershipAdmin` | `account_admin.py` | |
| `InvoiceAdmin` | `billing_admin.py` | Action: **Mark as Paid** → calls `BillingManager().activate_from_invoice` |
| `SubscriptionLogAdmin` | `billing_admin.py` | Read-only; no add / change / delete |
| `PlanAdmin` | `plan_admin.py` | Inline: `PlanFeatureInline` |
| `FeatureAdmin` | `plan_admin.py` | |

### Mark as Paid action

The `mark_as_paid` admin action on `InvoiceAdmin` calls `BillingManager().activate_from_invoice(invoice)` for each selected invoice, which in turn sets the account ACTIVE, extends the subscription window (renewal-aware), and fires the purchase confirmation email via `NotificationManager.send_subscription_purchased`.

---

## `run_billing_lifecycle` management command

```bash
python manage.py run_billing_lifecycle           # live run
python manage.py run_billing_lifecycle --dry-run # prints what would happen
```

Delegates to `BillingManager.run()`, which processes every non-TERMINATED account:

1. **TRIAL** — if `trial_end < today` → `move_to_waiting_activation()` → trial-expired email
2. **TRIAL** — if `trial_end` within `EXPIRING_SOON_DAYS` → trial-expiring email (deduped)
3. **ACTIVE** — if `period_end < today` → `move_to_waiting_activation()` → subscription-expired email
4. **ACTIVE** — if `period_end` within `EXPIRING_SOON_DAYS` → expiring-soon email (deduped)
5. **WAITING_ACTIVATION** — if waiting ≥ `TRIAL_WAITING_DAYS` or `SUBSCRIPTION_WAITING_DAYS` → `start_dunning()`
6. **DUNNING** — if dunning ≥ `TRIAL_DUNNING_DAYS` or `SUBSCRIPTION_DUNNING_DAYS` → `terminate()`

The dry-run output includes the origin (trial/paid) and exact threshold used for each account.

Recommended cron:

```
0 1 * * * /path/to/venv/bin/python /path/to/manage.py run_billing_lifecycle >> /var/log/saas_lifecycle.log 2>&1
```

---

## Settings reference

| Setting | Default | Purpose |
|---|---|---|
| `SAAS_TRIAL_DAYS` | `14` | Trial length |
| `SAAS_QUARTERLY_DAYS` | `90` | Quarterly subscription length |
| `SAAS_YEARLY_DAYS` | `365` | Yearly subscription length |
| `SAAS_TRIAL_WAITING_DAYS` | `7` | Grace window (trial origin) before dunning |
| `SAAS_SUBSCRIPTION_WAITING_DAYS` | `14` | Grace window (paid origin) before dunning |
| `SAAS_TRIAL_DUNNING_DAYS` | `7` | Dunning window (trial origin) before termination |
| `SAAS_SUBSCRIPTION_DUNNING_DAYS` | `14` | Dunning window (paid origin) before termination |
| `SAAS_EXPIRING_SOON_DAYS` | `7` | Days before expiry to send reminder |
| `SAAS_TAX_RATE` | `Decimal("0.18")` | Tax rate applied to invoices |
| `SAAS_OTP_EXPIRY_MINUTES` | `10` | OTP validity window |
| `DJANGO_EMAIL_BACKEND` | console (dev) | Django email backend |
| `DJANGO_DEFAULT_FROM_EMAIL` | `noreply@example.com` | Sender address |

---

## Extending the platform

### Adding a new feature key

1. Create a `Feature` record via admin (key, name, description).
2. Add `PlanFeature` rows for each relevant plan via the Plan admin inline.
3. Use `@require_feature("your_key")` in the product app.

### Adding a new lifecycle email

1. Add a `.txt` template in `saas_core/templates/saas_core/emails/`.
2. Add an `EMAIL_*` choice to `SubscriptionLog.Action`.
3. Add a named method on `NotificationManager` that calls `self._send(...)`.
4. Call it from the appropriate `BillingManager` method.

### Plugging in a payment gateway

`BillingManager().activate_from_invoice(invoice)` is the activation switch. Point your webhook handler at this method after verifying payment server-side — the rest of the lifecycle is unchanged.

### Downstream app dependency

```python
# In your product app's models.py
from saas_core.models import TenantModel          # extend for tenant-scoped models
from saas_core.entitlements import get_account_context, require_feature
```

Product apps must **not** import from `lifecycle.py`, `notifications.py`, or `models/billing.py` directly.

---

## Running locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
python manage.py migrate
python manage.py loaddata initial_plans
python manage.py createsuperuser
python manage.py runserver
```

Admin: http://127.0.0.1:8000/admin/
