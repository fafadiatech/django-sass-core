from django.conf import settings
from django.db import models


class Membership(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        MEMBER = "member", "Member"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saas_memberships",
    )
    account = models.ForeignKey(
        "saas_core.SaaSAccount",
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "account")]
        ordering = ["-joined_at"]

    def __str__(self):
        return f"{self.user} @ {self.account.handle} ({self.get_role_display()})"
