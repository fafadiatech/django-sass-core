# django-saas-core

> Stop rebuilding billing logic for every project. Drop `django-saas-core` into your Django backend and start monetizing on day one.

`django-saas-core` is a reusable Django app that gives your SaaS product a complete commercial foundation — tenant accounts, subscription plans, feature gating, billing lifecycle, and transactional emails — without you having to design any of it from scratch. Works with standard Django views and Django REST Framework.

---

## What it does for your product

### One account per company, cleanly isolated

Every customer signs up as a **SaaS Account** — a named tenant that owns its own users, plan, and billing history. Your product apps reference the account as a foreign key and never need to worry about cross-tenant data leaking.

### Plans that gate features automatically

You define a **feature catalog** (e.g. `time_tracking`, `project_management`, `dms`) and map features to **plans** (Starter, Growth, Enterprise — billed Quarterly or Yearly). At runtime, every request resolves to a feature flag map for the account. One decorator is all it takes to gate a view:

```python
from saas_core.entitlements import require_feature

@require_feature("time_tracking")
def timesheet_view(request):
    ...
```

### A billing lifecycle that runs itself

Accounts move through a well-defined lifecycle: **Trial → Active → Waiting Activation → Dunning → Terminated**. A daily management command advances states automatically. Payment is intentionally offline — an operator marks an invoice paid, and the subscription activates. No payment gateway required to get started.

### Emails that go out at the right moment — and only once

Lifecycle emails (trial started, expiring soon, dunning notice, termination) fire automatically at the correct transitions. Built-in deduplication ensures the same notice is never sent twice.

### An admin surface for your operators

A customised Django admin gives your platform operators everything they need: cross-tenant account views, one-click invoice activation, and a read-only subscription audit log.

---

## Who is it for?

- **Teams building B2B SaaS on Django** who want subscription billing without a third-party gateway dependency.
- **Consultancies and agencies** who ship multiple products and want a reusable billing foundation.
- **Product builders** who want to start with manual/offline payments and bolt on Stripe or Razorpay later.

---

## Key concepts at a glance

| Concept | What it represents |
|---|---|
| **SaaS Account** | One customer company — the commercial and isolation boundary |
| **Membership** | A user belonging to an account (Admin or Member role) |
| **Plan** | A named tier + billing interval with a per-seat price |
| **Feature** | A named product capability key (e.g. `dms`, `finance`) |
| **Feature flag** | Whether a feature is on or off for a specific account |
| **Invoice** | A SaaS subscription charge — not a client-facing invoice |
| **Subscription Log** | Append-only audit trail of every commercial and email event |

---

## Subscription lifecycle

```
Signup → Trial → (paid) → Active → (unpaid at expiry) → Waiting Activation
                                                              ↓ (grace ends)
                                                           Dunning
                                                              ↓ (final window)
                                                          Terminated
```

At any point a paid invoice moves the account back to **Active**.

---

## What it does NOT do

- Payment gateway integration (Stripe, Razorpay, etc.) — this is a deliberate non-goal for the baseline
- Customer / project invoicing (billing your clients for professional services)
- SMS or push notifications
- Multi-account switching for a single user

These can be added on top without modifying `django-saas-core`.

---

## Quick start

Install directly from GitHub:

```bash
pip install git+https://github.com/fafadiatech/django-saas-core.git
```

Or pin to a specific tag or branch:

```bash
pip install git+https://github.com/fafadiatech/django-saas-core.git@main
```

To add it to your `requirements.txt`:

```
git+https://github.com/fafadiatech/django-saas-core.git@main
```

If you are building a **Django REST Framework** API, install the optional DRF extras so that tenant context is resolved after DRF authenticates each request:

```bash
pip install "django-saas-core[drf]"
```

For local development, install in editable mode:

```bash
pip install -e .            # standard Django views
pip install -e ".[drf]"     # + DRF support
```

Add to `INSTALLED_APPS`:

```python
INSTALLED_APPS = [
    ...
    "saas_core",
    "saas_core.otp",
]
```

Run migrations and load the pre-built plan tiers:

```bash
python manage.py migrate
python manage.py loaddata initial_plans
```

See [TUTORIAL.md](TUTORIAL.md) for a full walkthrough from signup to subscription activation.

---

## Documentation

| Document | Audience | Contents |
|---|---|---|
| [TUTORIAL.md](TUTORIAL.md) | Product builders & integrators | Step-by-step walkthrough: signup, plans, billing, feature gating |
| [DEVNOTES.md](DEVNOTES.md) | Contributors & platform engineers | Models, lifecycle internals, admin customisation, extension points |

---

## License

MIT
