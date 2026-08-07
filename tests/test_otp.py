"""
Tests for EmailOTP.is_valid() and .verify().
"""

import datetime

from django.test import TestCase
from django.utils import timezone

from saas_core.otp.models import EmailOTP


def _make_otp(email="user@example.com", is_used=False, expires_in_minutes=10):
    """Create an EmailOTP with a predictable expiry."""
    expires_at = timezone.now() + datetime.timedelta(minutes=expires_in_minutes)
    return EmailOTP.objects.create(
        email=email,
        is_used=is_used,
        expires_at=expires_at,
    )


class IsValidTests(TestCase):
    def test_fresh_unused_otp_is_valid(self):
        otp = _make_otp()
        self.assertTrue(otp.is_valid())

    def test_used_otp_is_invalid(self):
        otp = _make_otp(is_used=True)
        self.assertFalse(otp.is_valid())

    def test_expired_otp_is_invalid(self):
        otp = _make_otp(expires_in_minutes=-1)
        self.assertFalse(otp.is_valid())


class VerifyTests(TestCase):
    def test_correct_code_on_valid_otp_returns_true(self):
        otp = _make_otp()
        otp.code = "123456"
        otp.save(update_fields=["code"])
        self.assertTrue(otp.verify("123456"))

    def test_verify_marks_otp_as_used(self):
        otp = _make_otp()
        otp.code = "123456"
        otp.save(update_fields=["code"])
        otp.verify("123456")
        otp.refresh_from_db()
        self.assertTrue(otp.is_used)

    def test_wrong_code_returns_false(self):
        otp = _make_otp()
        otp.code = "123456"
        otp.save(update_fields=["code"])
        self.assertFalse(otp.verify("000000"))

    def test_wrong_code_does_not_mark_used(self):
        otp = _make_otp()
        otp.code = "123456"
        otp.save(update_fields=["code"])
        otp.verify("000000")
        otp.refresh_from_db()
        self.assertFalse(otp.is_used)

    def test_correct_code_on_expired_otp_returns_false(self):
        otp = _make_otp(expires_in_minutes=-1)
        otp.code = "123456"
        otp.save(update_fields=["code"])
        self.assertFalse(otp.verify("123456"))

    def test_correct_code_on_already_used_otp_returns_false(self):
        otp = _make_otp(is_used=True)
        otp.code = "123456"
        otp.save(update_fields=["code"])
        self.assertFalse(otp.verify("123456"))
