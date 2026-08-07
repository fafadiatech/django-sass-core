from django.db import models


class Invoice(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        OPEN = "open", "Open"
        PAID = "paid", "Paid"
        CANCELLED = "cancelled", "Cancelled"
        BAD_DEBT = "bad_debt", "Bad Debt"

    class Interval(models.TextChoices):
        QUARTERLY = "quarterly", "Quarterly"
        YEARLY = "yearly", "Yearly"

    account = models.ForeignKey(
        "saas_core.SaaSAccount",
        on_delete=models.CASCADE,
        related_name="invoices",
    )
    plan = models.ForeignKey(
        "saas_core.Plan",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invoices",
    )
    seats = models.PositiveIntegerField(default=1)
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )
    interval = models.CharField(
        max_length=20,
        choices=Interval.choices,
        blank=True,
    )
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"INV-{self.pk} | {self.account.handle} | {self.get_status_display()}"


class SubscriptionLog(models.Model):
    """Append-only audit trail of subscription and notification events."""

    class Action(models.TextChoices):
        TRIAL_STARTED = "trial_started", "Trial Started"
        INVOICE_CREATED = "invoice_created", "Invoice Created"
        INVOICE_PAID = "invoice_paid", "Invoice Paid"
        ACTIVATED = "activated", "Activated"
        WAITING_ACTIVATION = "waiting_activation", "Waiting Activation"
        DUNNING_STARTED = "dunning_started", "Dunning Started"
        TERMINATED = "terminated", "Terminated"
        # Email deduplication markers
        EMAIL_TRIAL_STARTED = "email_trial_started", "Email: Trial Started"
        EMAIL_TRIAL_EXPIRING = "email_trial_expiring", "Email: Trial Expiring"
        EMAIL_TRIAL_EXPIRED = "email_trial_expired", "Email: Trial Expired"
        EMAIL_PURCHASED = "email_purchased", "Email: Purchased"
        EMAIL_EXPIRING_SOON = "email_expiring_soon", "Email: Expiring Soon"
        EMAIL_DUNNING = "email_dunning", "Email: Dunning"
        EMAIL_TERMINATED = "email_terminated", "Email: Terminated"
        EMAIL_TERMINATION_APPROVAL = (
            "email_termination_approval",
            "Email: Termination Approval",
        )

    account = models.ForeignKey(
        "saas_core.SaaSAccount",
        on_delete=models.CASCADE,
        related_name="subscription_logs",
    )
    action = models.CharField(max_length=50, choices=Action.choices)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.account.handle} | {self.get_action_display()} | {self.created_at:%Y-%m-%d}"
