"""
NotificationManager — all platform lifecycle and identity emails.

Each public method corresponds to one lifecycle event and is responsible for:
  1. Deduplication — skip if already sent (checked via SubscriptionLog).
  2. Rendering — loads subject + body from a Django template file.
  3. Sending — delegates to django.core.mail.send_mail.
  4. Logging — writes an EMAIL_* action to SubscriptionLog on success.

Email templates live in:
    saas_core/templates/saas_core/emails/<event>.txt

Template format — line 1 is the subject, everything after the first blank
line is the body.  Templates are standard Django templates and receive the
context dict documented on each method.

Downstream apps can override any template by placing a file at the same
relative path inside their own app's templates/ directory.
"""

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string

from saas_core import constants
from saas_core.models.billing import SubscriptionLog


class NotificationManager:
    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _already_sent(self, account, email_action: str) -> bool:
        """True if this email action is already logged for the account."""
        return SubscriptionLog.objects.filter(
            account=account, action=email_action
        ).exists()

    def _render(self, template_name: str, context: dict) -> tuple[str, str]:
        """
        Render *template_name* and split into (subject, body).
        Line 1 → subject; everything after the first blank line → body.
        """
        rendered = render_to_string(
            f"saas_core/emails/{template_name}.txt", context
        ).strip()
        parts = rendered.split("\n", 1)
        subject = parts[0].strip()
        body = parts[1].lstrip("\n") if len(parts) > 1 else ""
        return subject, body

    def _send(
        self,
        account,
        email_action: str,
        template_name: str,
        context: dict,
        recipients: list[str] | None = None,
    ) -> bool:
        """
        Core send path used by every public method.
        Returns True if the email was sent, False if deduplicated/skipped.
        """
        if self._already_sent(account, email_action):
            return False

        subject, body = self._render(template_name, context)
        to = recipients or account.get_admin_emails()

        send_mail(
            subject=subject,
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=to,
            fail_silently=False,
        )

        SubscriptionLog.objects.create(
            account=account,
            action=email_action,
            note=f"Sent to: {', '.join(to)}",
        )
        return True

    # ------------------------------------------------------------------
    # Signup / identity
    # ------------------------------------------------------------------

    def send_otp(self, email: str, code: str) -> None:
        """Send an email OTP verification code. No deduplication."""
        subject, body = self._render(
            "otp_verification",
            {"code": code, "expiry_minutes": constants.OTP_EXPIRY_MINUTES},
        )
        send_mail(
            subject=subject,
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            fail_silently=False,
        )

    # ------------------------------------------------------------------
    # Trial events
    # ------------------------------------------------------------------

    def send_trial_started(self, account) -> bool:
        return self._send(
            account,
            SubscriptionLog.Action.EMAIL_TRIAL_STARTED,
            "trial_started",
            {"account": account},
        )

    def send_trial_expiring(self, account) -> bool:
        return self._send(
            account,
            SubscriptionLog.Action.EMAIL_TRIAL_EXPIRING,
            "trial_expiring",
            {"account": account},
        )

    def send_trial_expired(self, account) -> bool:
        return self._send(
            account,
            SubscriptionLog.Action.EMAIL_TRIAL_EXPIRED,
            "trial_expired",
            {"account": account},
        )

    # ------------------------------------------------------------------
    # Subscription events
    # ------------------------------------------------------------------

    def send_subscription_purchased(self, account) -> bool:
        return self._send(
            account,
            SubscriptionLog.Action.EMAIL_PURCHASED,
            "subscription_purchased",
            {"account": account},
        )

    def send_expiring_soon(self, account) -> bool:
        return self._send(
            account,
            SubscriptionLog.Action.EMAIL_EXPIRING_SOON,
            "expiring_soon",
            {"account": account},
        )

    def send_subscription_expired(self, account) -> bool:
        return self._send(
            account,
            SubscriptionLog.Action.EMAIL_TRIAL_EXPIRED,
            "subscription_expired",
            {"account": account},
        )

    # ------------------------------------------------------------------
    # Collections / dunning
    # ------------------------------------------------------------------

    def send_dunning_notice(self, account) -> bool:
        return self._send(
            account,
            SubscriptionLog.Action.EMAIL_DUNNING,
            "dunning_notice",
            {"account": account},
        )

    # ------------------------------------------------------------------
    # Termination
    # ------------------------------------------------------------------

    def send_account_terminated(self, account) -> bool:
        return self._send(
            account,
            SubscriptionLog.Action.EMAIL_TERMINATED,
            "account_terminated",
            {"account": account},
        )

    def send_termination_approval_requested(
        self, account, operator_emails: list[str]
    ) -> bool:
        """
        Notifies platform operators (staff users) that an account was terminated.
        Uses a separate dedup key so it does not suppress the tenant-facing email.
        """
        return self._send(
            account,
            SubscriptionLog.Action.EMAIL_TERMINATION_APPROVAL,
            "termination_approval",
            {"account": account},
            recipients=operator_emails,
        )
