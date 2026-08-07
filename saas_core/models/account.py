from django.db import models


class SaaSAccount(models.Model):
    class Status(models.TextChoices):
        TRIAL = "trial", "Trial"
        ACTIVE = "active", "Active"
        WAITING_ACTIVATION = "waiting_activation", "Waiting Activation"
        DUNNING = "dunning", "Dunning"
        TERMINATED = "terminated", "Terminated"

    handle = models.SlugField(max_length=100, unique=True)
    display_name = models.CharField(max_length=200)
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.TRIAL,
    )
    plan = models.ForeignKey(
        "saas_core.Plan",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="accounts",
    )

    # Trial window
    trial_start = models.DateField(null=True, blank=True)
    trial_end = models.DateField(null=True, blank=True)

    # Active subscription window (set on each paid activation)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)

    seat_limit = models.PositiveIntegerField(default=5)
    contact_email = models.EmailField()
    timezone = models.CharField(max_length=100, default="UTC")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.handle} ({self.get_status_display()})"

    # ------------------------------------------------------------------
    # Business logic helpers
    # ------------------------------------------------------------------

    def is_subscription_active(self) -> bool:
        """
        Returns True when the account has live access.
        Trial: status=TRIAL and trial not yet ended.
        Paid: status=ACTIVE and period not yet ended.
        """
        from django.utils import timezone

        today = timezone.now().date()
        if self.status == self.Status.TRIAL:
            return self.trial_end is None or self.trial_end >= today
        if self.status == self.Status.ACTIVE:
            return self.period_end is None or self.period_end >= today
        return False

    @property
    def seats_in_use(self) -> int:
        return self.memberships.filter(is_active=True).count()

    def get_admin_emails(self) -> list[str]:
        """Returns emails of Admin-role members; falls back to contact_email."""
        from saas_core.models.membership import Membership

        admin_emails = list(
            self.memberships.filter(
                role=Membership.Role.ADMIN, is_active=True
            ).values_list("user__email", flat=True)
        )
        return admin_emails if admin_emails else [self.contact_email]


class AccountAddon(models.Model):
    account = models.ForeignKey(
        SaaSAccount, on_delete=models.CASCADE, related_name="addons"
    )
    feature = models.ForeignKey(
        "saas_core.Feature", on_delete=models.CASCADE, related_name="addon_overrides"
    )
    is_enabled = models.BooleanField(default=True)

    class Meta:
        unique_together = [("account", "feature")]

    def __str__(self):
        state = "enabled" if self.is_enabled else "disabled"
        return f"{self.account.handle} / {self.feature.key} ({state})"
