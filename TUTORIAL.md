# Tutorial — django-saas-core

A complete walkthrough from installation to a fully working multi-tenant SaaS platform. By the end you will have:

- A tenant signing up with email OTP verification
- An account on a trial plan with feature flags resolved
- A subscription invoice created and activated by an operator
- The daily lifecycle runner advancing accounts through expiry and dunning
- A product app view gated behind a feature flag

---

## Prerequisites

- Python 3.10+
- Django 4.2
- `django-saas-core` installed (or cloned locally)

---

## Step 1 — Install and configure

Install the package:

```bash
pip install django-saas-core
# or, from source:
pip install -e /path/to/django-saas-core
```

Add it to your project's `INSTALLED_APPS`:

```python
# settings.py
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "saas_core",
    "saas_core.otp",
    # ... your product apps
]
```

Configure email (console for development, real backend in production):

```python
# Development
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "noreply@yourproduct.com"

# Production example (SMTP)
# EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
# EMAIL_HOST = "smtp.sendgrid.net"
# ...
```

Optionally adjust lifecycle timing (all have sensible defaults):

```python
SAAS_TRIAL_DAYS = 14          # how long a trial lasts
SAAS_WAITING_DAYS = 7         # grace period before dunning kicks in
SAAS_DUNNING_DAYS = 14        # dunning window before termination
SAAS_EXPIRING_SOON_DAYS = 7   # days before expiry to send a reminder
```

Run migrations and load the pre-built plans:

```bash
python manage.py migrate
python manage.py loaddata initial_plans
python manage.py createsuperuser   # to access the admin
```

---

## Step 2 — Set up your feature catalog

Open the Django admin at `/admin/` and sign in.

Go to **SaaS Core → Features** and create the capabilities your product offers. Use short, stable slugs — these become your gate keys in code.

| Key | Name |
|---|---|
| `project_management` | Project Management |
| `time_tracking` | Time Tracking |
| `finance` | Finance & Invoicing |
| `dms` | Document Management |

Next, go to **SaaS Core → Plans** and open each plan. Use the **Plan features** inline to assign features and (optionally) numeric limits.

Example — Starter Quarterly:

| Feature | Enabled | Limit |
|---|---|---|
| `project_management` | Yes | 5 projects |
| `time_tracking` | Yes | — (unlimited) |
| `finance` | No | — |
| `dms` | No | — |

Example — Growth Yearly:

| Feature | Enabled | Limit |
|---|---|---|
| `project_management` | Yes | — |
| `time_tracking` | Yes | — |
| `finance` | Yes | — |
| `dms` | No | — |

---

## Step 3 — Sign up a new tenant

In a real product, your signup view would collect the account handle and user email, then call into the platform. Here is what that flow looks like:

### 3a. Issue and verify an email OTP

```python
from saas_core.otp.models import EmailOTP
from saas_core.notifications import NotificationManager

notification_manager = NotificationManager()

def signup_request_otp(email: str) -> None:
    otp = EmailOTP.objects.create(email=email)
    notification_manager.send_otp(email, otp.code)
    # In development the code prints to the console instead of sending.

def signup_verify_otp(email: str, submitted_code: str) -> bool:
    otp = EmailOTP.objects.filter(email=email, is_used=False).order_by("-created_at").first()
    if otp and otp.verify(submitted_code):
        return True
    return False
```

### 3b. Create the account and start the trial

```python
from django.contrib.auth import get_user_model
from saas_core.models import SaaSAccount, Membership, Plan
from saas_core.lifecycle import BillingManager

User = get_user_model()
billing = BillingManager()

def create_tenant(handle: str, display_name: str, email: str, password: str):
    # Create the Django user
    user = User.objects.create_user(username=email, email=email, password=password)

    # Create the SaaS account
    account = SaaSAccount.objects.create(
        handle=handle,
        display_name=display_name,
        contact_email=email,
    )

    # Make the user an Admin member
    Membership.objects.create(user=user, account=account, role=Membership.Role.ADMIN)

    # Put the account on the Starter Quarterly trial plan
    starter_plan = Plan.objects.get(tier=Plan.Tier.STARTER, interval=Plan.Interval.QUARTERLY)
    billing.start_trial(account, starter_plan)

    return account, user
```

After calling `start_trial`:

- The account status is `TRIAL` with `trial_end` set 14 days out.
- A `TRIAL_STARTED` entry is written to the Subscription Log.
- A welcome email is sent to the account admin.

---

## Step 4 — Resolve feature flags on every request

### 4a. Add the account middleware

`django-saas-core` ships a ready-made middleware. Add it to `settings.py` after `AuthenticationMiddleware`:

```python
# settings.py
MIDDLEWARE = [
    ...
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "saas_core.middleware.SaaSAccountMiddleware",
    ...
]
```

On every authenticated request the middleware sets two attributes:

| Attribute | Type | Contents |
|---|---|---|
| `request.saas_account` | `SaaSAccount \| None` | The tenant account for this user |
| `request.saas_feature_flags` | `dict[str, bool]` | Full feature flag map, resolved once per request |

Flags are computed once here and reused by `require_feature`, `RequireFeatureMixin`, and any view that reads `request.saas_feature_flags` directly — no extra database queries.

### 4b. Using Django REST Framework?

Django REST Framework authenticates at the *view* level (inside `APIView.initial()`), which runs **after** all middleware. This means `SaaSAccountMiddleware` cannot see DRF-authenticated users — its `request.user.is_authenticated` check returns `False` for token or JWT requests before the view has run.

`django-saas-core` ships ready-to-use authentication classes that fix this. Install the optional extras first:

```bash
pip install django-saas-core[drf]   # token / session / basic
pip install django-saas-core[jwt]   # JWT support (includes drf)
```

Then point `DEFAULT_AUTHENTICATION_CLASSES` at the class matching your backend — **no extra file needed**:

```python
# settings.py

# Token authentication
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "saas_core.authentication.SaaSTokenAuthentication",
    ],
}

# Session authentication
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "saas_core.authentication.SaaSSessionAuthentication",
    ],
}

# JWT authentication (requires django-saas-core[jwt])
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "saas_core.authentication.SaaSJWTAuthentication",
    ],
}
```

Each class calls the real backend's `authenticate()` method and, on success, attaches `request.saas_account` and `request.saas_feature_flags` to the request — exactly what the middleware would have set. All feature-gating helpers work identically in both DRF and standard Django views.

**Custom or third-party backends?** Use `make_saas_auth_class` to wrap any DRF backend in one line, directly in `settings.py`:

```python
# settings.py
from knox.auth import TokenAuthentication as KnoxAuth
from saas_core.authentication import make_saas_auth_class

SaaSKnoxAuthentication = make_saas_auth_class(KnoxAuth)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [SaaSKnoxAuthentication],
}
```

> **Keep the middleware too.** If your project serves both standard Django views (session auth) and DRF API views (token/JWT auth), keep `SaaSAccountMiddleware` in `MIDDLEWARE` for the former and use the pre-built classes for the latter. They set the same attributes and do not conflict.

> **Migrating from an earlier setup?** If you previously created `yourproject/authentication.py` with `SaaSAuthenticationMixin`, it continues to work unchanged. You can optionally delete that file and point `settings.py` at the library class directly.

### 4c. Gate a view with a feature flag

**Function-based views** — use the `require_feature` decorator:

```python
from saas_core.entitlements import require_feature

@require_feature("time_tracking")
def log_hours(request):
    # Only reaches here if:
    #   - account subscription is active (trial or paid)
    #   - time_tracking flag is True for this account's plan
    ...
```

**Class-based views** — use `RequireFeatureMixin`:

```python
from saas_core.entitlements import RequireFeatureMixin
from django.views.generic import ListView

class TimesheetView(RequireFeatureMixin, ListView):
    required_feature = "time_tracking"
    ...
```

The mixin runs its check in `dispatch()`, before any `get()`/`post()` handler, so it composes cleanly with Django's other mixins:

```python
from django.contrib.auth.mixins import LoginRequiredMixin

class TimesheetView(LoginRequiredMixin, RequireFeatureMixin, ListView):
    required_feature = "time_tracking"
    ...
```

If the feature key needs to be resolved dynamically (e.g. from a URL parameter), override `get_required_feature()` instead of setting the class attribute:

```python
class ReportView(RequireFeatureMixin, DetailView):
    def get_required_feature(self):
        return self.kwargs["report_type"]  # e.g. "finance", "dms"
```

In all cases, if either condition fails the user gets a 403. Django staff (platform operators) bypass the check entirely.

### 4d. Read flags and limits manually

Because the middleware already resolved flags, you can read them straight off the request:

```python
def project_list(request):
    if not request.saas_account or not request.saas_account.is_subscription_active():
        return redirect("subscription_expired")

    # Flags are already on the request — no extra query
    if request.saas_feature_flags.get("project_management"):
        ...
```

When you also need **limits** (numeric caps), call `get_account_context()` which bundles everything together:

```python
from saas_core.entitlements import get_account_context

def project_list(request):
    ctx = get_account_context(request.saas_account)

    if not ctx["is_active"]:
        return redirect("subscription_expired")

    project_limit = ctx["feature_limits"].get("project_management")  # int or None
    flags = ctx["feature_flags"]
    # flags == {"project_management": True, "time_tracking": True, "finance": False, ...}
    ...
```

### 4e. Isolating product model data with TenantModel

Every product model that belongs to a tenant needs a `ForeignKey` to `SaaSAccount`
and must scope all queries to that account. `django-saas-core` ships `TenantModel`,
an abstract base class that provides both automatically.

**The rule:** extend `TenantModel` instead of `models.Model` for any model whose
rows belong to a single tenant.

```python
# Before — manual wiring, easy to forget either piece
from django.db import models
from saas_core.models import SaaSAccount
from saas_core.managers import TenantManager

class Todo(models.Model):
    account = models.ForeignKey(SaaSAccount, on_delete=models.CASCADE, related_name="todos")
    title   = models.CharField(max_length=255)
    done    = models.BooleanField(default=False)
    objects = TenantManager()

# After — TenantModel provides the FK and manager automatically
from django.db import models
from saas_core.models import TenantModel

class Todo(TenantModel):
    title = models.CharField(max_length=255)
    done  = models.BooleanField(default=False)
```

`TenantModel` contributes:

| What | Detail |
|---|---|
| `account` FK | `ForeignKey(SaaSAccount, on_delete=CASCADE)` |
| `objects` | `TenantManager` with `.for_account()` |

The reverse accessor on `SaaSAccount` is `account.todo_set` (Django derives it
from the class name). To use a custom name, override the `account` field in the
subclass:

```python
class Todo(TenantModel):
    account = models.ForeignKey(          # override for a custom related_name
        SaaSAccount,
        on_delete=models.CASCADE,
        related_name="todos",
    )
    title = models.CharField(max_length=255)
    done  = models.BooleanField(default=False)
```

**Query in a function-based view:**

```python
def todo_list(request):
    todos = Todo.objects.for_account(request.saas_account)
    # Chains with normal queryset methods
    open_todos = Todo.objects.for_account(request.saas_account).filter(done=False)
    ...
```

**Query in a class-based view — override `get_queryset()`:**

```python
from saas_core.entitlements import RequireFeatureMixin
from django.views.generic import ListView

class TodoListView(RequireFeatureMixin, ListView):
    required_feature = "project_management"
    model = Todo

    def get_queryset(self):
        return Todo.objects.for_account(self.request.saas_account)
```

**Always stamp the account on creation:**

```python
Todo.objects.create(
    account=request.saas_account,
    title=request.POST["title"],
)
```

**Why not auto-filter in `get_queryset()`?**

Filtering transparently in the manager's `get_queryset()` requires a
thread-local to hold the current account. Thread-locals are implicit, make
unit tests harder, and break management commands and the Django admin where
there is no request context. The explicit `.for_account(account)` call keeps
tenancy visible at every call site — if a developer forgets it they see
all-tenant data immediately in testing, rather than a silent production leak.

**Using TenantModel with Django REST Framework:**

DRF ViewSets encourage setting a class-level `queryset` attribute. For tenant
models this is a critical mistake — it returns every tenant's rows to every
caller. Always override `get_queryset()` instead.

```python
# todos/serializers.py
from rest_framework import serializers
from .models import Todo

class TodoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Todo
        fields = ["id", "title", "done"]
        # Note: "account" is intentionally excluded — it is stamped
        # server-side in perform_create, never accepted from the client.
```

```python
# todos/views.py
from rest_framework import viewsets
from .models import Todo
from .serializers import TodoSerializer

class TodoViewSet(viewsets.ModelViewSet):
    serializer_class = TodoSerializer

    # WRONG — exposes every tenant's todos to every authenticated user:
    # queryset = Todo.objects.all()

    def get_queryset(self):
        # Scope every list / retrieve / update / destroy to the caller's account.
        return Todo.objects.for_account(self.request.saas_account)

    def perform_create(self, serializer):
        # Stamp the account on write so the client cannot spoof it.
        serializer.save(account=self.request.saas_account)
```

The same pattern applies to `APIView` and `GenericAPIView` subclasses —
override `get_queryset()` and never pass `account` as a writable serializer
field.

---

## Step 5 — Tenant requests a paid plan

When a tenant admin chooses a plan from your billing UI, create an invoice and wait for operator activation:

```python
from saas_core.models import Plan
from saas_core.lifecycle import BillingManager

billing = BillingManager()

def request_subscription(account, plan_id: int, seats: int):
    plan = Plan.objects.get(pk=plan_id, is_active=True)
    invoice = billing.create_subscription_invoice(account, plan, seats)
    # invoice.status == "open"
    # invoice.total_amount includes tax at SAAS_TAX_RATE
    return invoice
```

The invoice is now visible in the admin. The account status stays unchanged — payment is offline, so nothing activates until an operator acts.

---

## Step 6 — Operator activates the subscription

The platform operator opens `/admin/saas_core/invoice/`, selects the open invoice, and runs the **"Mark selected invoices as Paid"** action.

Behind the scenes, this calls:

```python
from saas_core.lifecycle import BillingManager
BillingManager().activate_from_invoice(invoice)
```

What happens:
- Invoice status → `paid`, `paid_at` set.
- Account status → `ACTIVE`, `period_start` and `period_end` set (today + 90 or 365 days).
- `seat_limit` updated to match the invoice's seat count.
- `INVOICE_PAID` and `ACTIVATED` logged to Subscription Log.
- Purchase confirmation email sent to account admins.

---

## Step 7 — Per-account add-ons

Occasionally you want to enable a feature for one specific account that is not part of their plan — or disable one that is. Use `AccountAddon`:

```python
from saas_core.models import AccountAddon, Feature

# Enable DMS for this account even though their plan doesn't include it
feature = Feature.objects.get(key="dms")
AccountAddon.objects.update_or_create(
    account=account,
    feature=feature,
    defaults={"is_enabled": True},
)
```

Add-ons override the plan matrix and appear in the same `feature_flags` dict returned by `get_account_context`. No code changes needed in the product app.

---

## Step 8 — Run the daily lifecycle command

Set up a cron job to advance accounts automatically:

```
0 1 * * * /path/to/venv/bin/python /path/to/manage.py run_billing_lifecycle >> /var/log/saas_lifecycle.log 2>&1
```

The command processes every non-terminated account:

| Account state | Condition | What happens |
|---|---|---|
| Trial | Trial ended | → Waiting Activation + expired email |
| Trial | Ending within 7 days | Sends expiring-soon email (once) |
| Active | Period ended | → Waiting Activation + expiring email |
| Active | Ending within 7 days | Sends expiring-soon email (once) |
| Waiting Activation | Waiting ≥ 7 days | → Dunning + dunning email |
| Dunning | Dunning ≥ 14 days | → Terminated + termination emails |

Test it safely before going live:

```bash
python manage.py run_billing_lifecycle --dry-run
```

---

## Step 9 — Usage metering (optional)

If your product enforces resource quotas (e.g. storage, number of documents), record usage and check limits:

```python
from saas_core.models import UsageRecord, Feature
from saas_core.entitlements import get_account_context

# Record usage from your product app
def record_document_upload(account, size_mb: int):
    feature = Feature.objects.get(key="dms")
    UsageRecord.objects.create(account=account, feature=feature, value=size_mb)

# Check against the plan limit before allowing an action
def can_upload(account) -> bool:
    ctx = get_account_context(account)
    limit = ctx["feature_limits"].get("dms")  # None = unlimited
    if limit is None:
        return True
    current = UsageRecord.objects.filter(
        account=account, feature__key="dms"
    ).order_by("-recorded_at").first()
    return (current.value if current else 0) < limit
```

---

## Putting it all together

Here is the full happy-path sequence end-to-end:

```
1. User visits signup page
2. Product app calls: signup_request_otp(email)
   → EmailOTP created; code printed to console (dev)
3. User submits OTP
4. Product app calls: signup_verify_otp(email, code) → True
5. Product app calls: create_tenant(handle, display_name, email, password)
   → SaaSAccount (TRIAL), Membership (ADMIN), start_trial() called
   → Console prints "Trial started" email
6. User logs in; middleware (or SaaSAuthenticationMixin for DRF) sets request.saas_account
7. @require_feature("time_tracking") on view → passes (trial, flag on)
8. User picks Growth Yearly plan
9. Product app calls: create_subscription_invoice(account, plan, seats=10)
   → Invoice #1 created (OPEN, £690 + tax)
10. Operator opens /admin/, selects Invoice #1 → "Mark as Paid"
    → Account → ACTIVE until today + 365 days
    → Console prints "Subscription activated" email
11. Daily cron fires: run_billing_lifecycle
    → No action (period_end is far away)
12. 358 days later: expiring-soon email sent automatically
13. 365 days later: Account → WAITING_ACTIVATION
14. 7 days more: Account → DUNNING
15. 14 days more: Account → TERMINATED
    → Termination email to admins + operator notice
```

---

## Common questions

**Can a user belong to multiple accounts?**
Not in the current model. One active `Membership` per user is the assumed product constraint. This can be extended if needed.

**Can I use a payment gateway instead of manual activation?**
Yes. Point your webhook handler at `activate_from_invoice(invoice)` after verifying the payment. Everything else (status transitions, emails, audit log) is unchanged.

**How do I give a free trial extension?**
Update `account.trial_end` directly and save, or create a new invoice with a discounted amount. The lifecycle runner will respect the new date on its next run.

**How do I disable a feature for a specific account even though their plan enables it?**
Create an `AccountAddon` with `is_enabled=False`. It overrides the plan matrix.

**Where do I put my signup and billing views?**
`django-saas-core` does not ship views — it's a platform library. You build the UI in your product app and call into `saas_core.lifecycle` and `saas_core.entitlements`.
