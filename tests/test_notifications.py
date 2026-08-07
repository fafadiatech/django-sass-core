"""
Tests for NotificationManager.

All email-sending tests override the email backend to locmem so nothing is
sent to a real SMTP server.  Deduplication is the central behaviour under test.
"""

from django.core import mail
from django.test import TestCase, override_settings

from saas_core.models.billing import SubscriptionLog
from saas_core.notifications import NotificationManager
from tests.helpers import make_account, make_plan

LOCMEM = "django.core.mail.backends.locmem.EmailBackend"


@override_settings(
    EMAIL_BACKEND=LOCMEM,
    DEFAULT_FROM_EMAIL="noreply@test.com",
)
class RenderTests(TestCase):
    def test_render_returns_subject_and_body(self):
        nm = NotificationManager()
        plan = make_plan()
        account = make_account(plan=plan)
        account.trial_end = None

        subject, body = nm._render("trial_started", {"account": account})

        self.assertIsInstance(subject, str)
        self.assertTrue(len(subject) > 0)
        self.assertIsInstance(body, str)
        # Subject must be a single line (no newlines)
        self.assertNotIn("\n", subject)


@override_settings(
    EMAIL_BACKEND=LOCMEM,
    DEFAULT_FROM_EMAIL="noreply@test.com",
)
class AlreadySentTests(TestCase):
    def test_returns_false_when_no_log_row(self):
        account = make_account()
        nm = NotificationManager()
        result = nm._already_sent(account, SubscriptionLog.Action.EMAIL_TRIAL_STARTED)
        self.assertFalse(result)

    def test_returns_true_when_matching_log_row_exists(self):
        account = make_account()
        SubscriptionLog.objects.create(
            account=account,
            action=SubscriptionLog.Action.EMAIL_TRIAL_STARTED,
        )
        nm = NotificationManager()
        result = nm._already_sent(account, SubscriptionLog.Action.EMAIL_TRIAL_STARTED)
        self.assertTrue(result)


@override_settings(
    EMAIL_BACKEND=LOCMEM,
    DEFAULT_FROM_EMAIL="noreply@test.com",
)
class SendCoreTests(TestCase):
    def setUp(self):
        self.plan = make_plan()
        self.account = make_account(plan=self.plan, contact_email="admin@acme.com")
        self.nm = NotificationManager()

    def test_first_send_returns_true_and_adds_to_outbox(self):
        outbox_before = len(mail.outbox)
        result = self.nm._send(
            self.account,
            SubscriptionLog.Action.EMAIL_TRIAL_STARTED,
            "trial_started",
            {"account": self.account},
        )
        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), outbox_before + 1)

    def test_first_send_writes_log_row(self):
        self.nm._send(
            self.account,
            SubscriptionLog.Action.EMAIL_TRIAL_STARTED,
            "trial_started",
            {"account": self.account},
        )
        self.assertTrue(
            SubscriptionLog.objects.filter(
                account=self.account,
                action=SubscriptionLog.Action.EMAIL_TRIAL_STARTED,
            ).exists()
        )

    def test_second_send_returns_false_and_does_not_add_to_outbox(self):
        self.nm._send(
            self.account,
            SubscriptionLog.Action.EMAIL_TRIAL_STARTED,
            "trial_started",
            {"account": self.account},
        )
        outbox_after_first = len(mail.outbox)
        result = self.nm._send(
            self.account,
            SubscriptionLog.Action.EMAIL_TRIAL_STARTED,
            "trial_started",
            {"account": self.account},
        )
        self.assertFalse(result)
        self.assertEqual(len(mail.outbox), outbox_after_first)

    def test_custom_recipients_override_admin_emails(self):
        self.nm._send(
            self.account,
            SubscriptionLog.Action.EMAIL_TRIAL_STARTED,
            "trial_started",
            {"account": self.account},
            recipients=["custom@recipient.com"],
        )
        self.assertEqual(mail.outbox[-1].to, ["custom@recipient.com"])


@override_settings(
    EMAIL_BACKEND=LOCMEM,
    DEFAULT_FROM_EMAIL="noreply@test.com",
)
class NamedMethodTests(TestCase):
    def setUp(self):
        self.plan = make_plan()
        self.account = make_account(plan=self.plan, contact_email="admin@acme.com")
        self.nm = NotificationManager()

    def test_send_trial_started_sends_first_time(self):
        result = self.nm.send_trial_started(self.account)
        self.assertTrue(result)

    def test_send_trial_started_deduplicates_on_second_call(self):
        self.nm.send_trial_started(self.account)
        result = self.nm.send_trial_started(self.account)
        self.assertFalse(result)

    def test_send_dunning_notice_sends_first_time(self):
        result = self.nm.send_dunning_notice(self.account)
        self.assertTrue(result)

    def test_send_dunning_notice_deduplicates_on_second_call(self):
        self.nm.send_dunning_notice(self.account)
        result = self.nm.send_dunning_notice(self.account)
        self.assertFalse(result)

    def test_send_termination_approval_requested_uses_operator_emails(self):
        operator_emails = ["ops@platform.com"]
        self.nm.send_termination_approval_requested(self.account, operator_emails)
        self.assertEqual(mail.outbox[-1].to, operator_emails)

    def test_send_termination_approval_requested_deduplicates(self):
        self.nm.send_termination_approval_requested(self.account, ["ops@platform.com"])
        result = self.nm.send_termination_approval_requested(
            self.account, ["ops@platform.com"]
        )
        self.assertFalse(result)


@override_settings(
    EMAIL_BACKEND=LOCMEM,
    DEFAULT_FROM_EMAIL="noreply@test.com",
)
class SendOtpTests(TestCase):
    def test_send_otp_adds_to_outbox(self):
        nm = NotificationManager()
        outbox_before = len(mail.outbox)
        nm.send_otp("user@example.com", "123456")
        self.assertEqual(len(mail.outbox), outbox_before + 1)

    def test_send_otp_does_not_write_subscription_log(self):
        account = make_account()
        nm = NotificationManager()
        log_count_before = SubscriptionLog.objects.filter(account=account).count()
        nm.send_otp("user@example.com", "123456")
        log_count_after = SubscriptionLog.objects.filter(account=account).count()
        self.assertEqual(log_count_before, log_count_after)

    def test_send_otp_can_be_called_multiple_times(self):
        nm = NotificationManager()
        nm.send_otp("user@example.com", "111111")
        nm.send_otp("user@example.com", "222222")
        # Both sends must go through (no dedup)
        self.assertGreaterEqual(len(mail.outbox), 2)
