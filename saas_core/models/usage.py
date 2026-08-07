from django.db import models


class UsageRecord(models.Model):
    """
    Optional per-account, per-feature usage metering.
    Consumers record current usage here; the platform exposes limits
    alongside flags so product apps can enforce quotas.
    """

    account = models.ForeignKey(
        "saas_core.SaaSAccount",
        on_delete=models.CASCADE,
        related_name="usage_records",
    )
    feature = models.ForeignKey(
        "saas_core.Feature",
        on_delete=models.CASCADE,
        related_name="usage_records",
    )
    value = models.PositiveIntegerField(default=0)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-recorded_at"]

    def __str__(self):
        return f"{self.account.handle} / {self.feature.key} = {self.value}"
