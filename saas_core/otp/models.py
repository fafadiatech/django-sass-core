import random
import string

from django.db import models
from django.utils import timezone

from saas_core.constants import OTP_EXPIRY_MINUTES


def _generate_code() -> str:
    return "".join(random.choices(string.digits, k=6))


class EmailOTP(models.Model):
    """
    Short-lived 6-digit OTP for email verification during signup.

    Usage:
        otp = EmailOTP.objects.create(email="user@example.com")
        # ... send otp.code by email ...
        success = otp.verify("123456")
    """

    email = models.EmailField()
    code = models.CharField(max_length=6, default=_generate_code)
    is_used = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"OTP for {self.email} (used={self.is_used})"

    def save(self, *args, **kwargs):
        if not self.pk and not self.expires_at:
            from datetime import timedelta

            self.expires_at = timezone.now() + timedelta(minutes=OTP_EXPIRY_MINUTES)
        super().save(*args, **kwargs)

    def is_valid(self) -> bool:
        return not self.is_used and timezone.now() <= self.expires_at

    def verify(self, code: str) -> bool:
        """Returns True and marks used if the code matches and OTP is still valid."""
        if self.is_valid() and self.code == code:
            self.is_used = True
            self.save(update_fields=["is_used"])
            return True
        return False
