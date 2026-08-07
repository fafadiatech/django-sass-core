"""
BillingManager — subscription lifecycle state machine.

All state transitions live here.  The manager holds a NotificationManager
instance and calls named methods on it so every call site is self-documenting.

Transitions are idempotent: calling them on an account already in the target
state is a no-op.

Usage:

    from saas_core.lifecycle import BillingManager

    billing = BillingManager()
    billing.start_trial(account, plan)
    billing.activate_from_invoice(invoice)
    billing.run()            # called by the management command
"""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.utils import timezone

from saas_core import constants
from saas_core.models.account import SaaSAccount
from saas_core.models.billing import Invoice, SubscriptionLog
from saas_core.models.plan import Plan
from saas_core.notifications import NotificationManager


class BillingManager:
    notification_manager = NotificationManager()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _log(self, account: SaaSAccount, action: str, note: str = "") -> None:
        SubscriptionLog.objects.create(account=account, action=action, note=note)

    def _interval_days(self, interval: str) -> int:
        if interval == Plan.Interval.YEARLY:
            return constants.YEARLY_DAYS
        return constants.QUARTERLY_DAYS

    def _came_from_trial(self, account: SaaSAccount) -> bool:
        """
        True when the account has never had a paid activation window.
        Used to select the correct waiting / dunning window constants.
        """
        return account.period_end is None

    def _waiting_days(self, account: SaaSAccount) -> int:
        return (
            constants.TRIAL_WAITING_DAYS
            if self._came_from_trial(account)
            else constants.SUBSCRIPTION_WAITING_DAYS
        )

    def _dunning_days(self, account: SaaSAccount) -> int:
        return (
            constants.TRIAL_DUNNING_DAYS
            if self._came_from_trial(account)
            else constants.SUBSCRIPTION_DUNNING_DAYS
        )

    # ------------------------------------------------------------------
    # Lifecycle transitions
    # ------------------------------------------------------------------

    def start_trial(self, account: SaaSAccount, plan: Plan) -> None:
        """
        Called at signup.  Sets TRIAL, writes trial window, logs and emails.
        Idempotent if the account is already in trial.
        """
        if account.status == SaaSAccount.Status.TRIAL and account.trial_start:
            return

        today = timezone.now().date()
        account.status = SaaSAccount.Status.TRIAL
        account.plan = plan
        account.trial_start = today
        account.trial_end = today + timedelta(days=constants.TRIAL_DAYS)
        account.save(update_fields=["status", "plan", "trial_start", "trial_end"])

        self._log(account, SubscriptionLog.Action.TRIAL_STARTED)
        self.notification_manager.send_trial_started(account)

    def create_subscription_invoice(
        self, account: SaaSAccount, plan: Plan, seats: int
    ) -> Invoice:
        """
        Creates an OPEN invoice when a tenant requests a plan.
        Does NOT activate the subscription — an operator must mark it paid.
        """
        amount = plan.price_per_seat * Decimal(seats)
        tax_amount = (amount * constants.TAX_RATE).quantize(Decimal("0.01"))
        total_amount = amount + tax_amount

        invoice = Invoice.objects.create(
            account=account,
            plan=plan,
            seats=seats,
            amount=amount,
            tax_amount=tax_amount,
            total_amount=total_amount,
            status=Invoice.Status.OPEN,
            interval=plan.interval,
        )

        self._log(
            account,
            SubscriptionLog.Action.INVOICE_CREATED,
            note=f"Invoice #{invoice.pk} for plan '{plan.name}', {seats} seat(s)",
        )
        return invoice

    def activate_from_invoice(self, invoice: Invoice) -> None:
        """
        Called when an operator marks an invoice as Paid.
        Extends the subscription window and moves the account to ACTIVE.
        Idempotent if the invoice is already PAID.
        """
        if invoice.status == Invoice.Status.PAID:
            return

        now = timezone.now()
        today = now.date()
        days = self._interval_days(invoice.interval)

        # For renewals where the prior period hasn't fully lapsed, extend from
        # the existing period_end rather than resetting to today.
        account = invoice.account
        if (
            account.status == SaaSAccount.Status.ACTIVE
            and account.period_end
            and account.period_end > today
        ):
            period_start = account.period_start or today
            period_end = account.period_end + timedelta(days=days)
        else:
            period_start = today
            period_end = today + timedelta(days=days)

        invoice.status = Invoice.Status.PAID
        invoice.paid_at = now
        invoice.period_start = period_start
        invoice.period_end = period_end
        invoice.save(update_fields=["status", "paid_at", "period_start", "period_end"])

        account.status = SaaSAccount.Status.ACTIVE
        account.plan = invoice.plan
        account.seat_limit = invoice.seats
        account.period_start = period_start
        account.period_end = period_end
        account.save(
            update_fields=["status", "plan", "seat_limit", "period_start", "period_end"]
        )

        self._log(
            account,
            SubscriptionLog.Action.INVOICE_PAID,
            note=f"Invoice #{invoice.pk} paid",
        )
        self._log(
            account,
            SubscriptionLog.Action.ACTIVATED,
            note=f"Active until {account.period_end}",
        )
        self.notification_manager.send_subscription_purchased(account)

    def move_to_waiting_activation(self, account: SaaSAccount) -> None:
        """
        Moves a TRIAL or ACTIVE account to WAITING_ACTIVATION when its period
        ends without payment.  Idempotent.
        """
        if account.status == SaaSAccount.Status.WAITING_ACTIVATION:
            return

        came_from_trial = self._came_from_trial(account)
        account.status = SaaSAccount.Status.WAITING_ACTIVATION
        account.save(update_fields=["status"])

        self._log(account, SubscriptionLog.Action.WAITING_ACTIVATION)

        if came_from_trial:
            self.notification_manager.send_trial_expired(account)
        else:
            self.notification_manager.send_subscription_expired(account)

    def start_dunning(self, account: SaaSAccount) -> None:
        """
        Escalates WAITING_ACTIVATION to DUNNING after the grace window ends.
        Idempotent.
        """
        if account.status == SaaSAccount.Status.DUNNING:
            return

        account.status = SaaSAccount.Status.DUNNING
        account.save(update_fields=["status"])

        self._log(account, SubscriptionLog.Action.DUNNING_STARTED)
        self.notification_manager.send_dunning_notice(account)

    def terminate(self, account: SaaSAccount, reason: str = "") -> None:
        """
        Terminates the account.  Notifies admins and platform operators.
        Idempotent.
        """
        if account.status == SaaSAccount.Status.TERMINATED:
            return

        account.status = SaaSAccount.Status.TERMINATED
        account.save(update_fields=["status"])

        self._log(account, SubscriptionLog.Action.TERMINATED, note=reason)
        self.notification_manager.send_account_terminated(account)

        User = get_user_model()
        operator_emails = list(
            User.objects.filter(is_staff=True, is_active=True).values_list(
                "email", flat=True
            )
        )
        if operator_emails:
            self.notification_manager.send_termination_approval_requested(
                account, operator_emails
            )

    # ------------------------------------------------------------------
    # Per-account daily evaluation
    # ------------------------------------------------------------------

    def advance_account(self, account: SaaSAccount, today: date) -> list[str]:
        """
        Evaluate a single non-terminated account and apply any due transitions.
        Returns a list of human-readable action strings for command output.
        """
        actions: list[str] = []
        status = account.status

        if status == SaaSAccount.Status.TRIAL:
            if account.trial_end and account.trial_end < today:
                self.move_to_waiting_activation(account)
                actions.append(f"{account.handle}: TRIAL → WAITING_ACTIVATION")
            elif (
                account.trial_end
                and (account.trial_end - today).days <= constants.EXPIRING_SOON_DAYS
            ):
                sent = self.notification_manager.send_trial_expiring(account)
                if sent:
                    actions.append(f"{account.handle}: sent trial-expiring notice")

        elif status == SaaSAccount.Status.ACTIVE:
            if account.period_end and account.period_end < today:
                self.move_to_waiting_activation(account)
                actions.append(f"{account.handle}: ACTIVE → WAITING_ACTIVATION")
            elif (
                account.period_end
                and (account.period_end - today).days <= constants.EXPIRING_SOON_DAYS
            ):
                sent = self.notification_manager.send_expiring_soon(account)
                if sent:
                    actions.append(f"{account.handle}: sent expiring-soon notice")

        elif status == SaaSAccount.Status.WAITING_ACTIVATION:
            waiting_log = (
                SubscriptionLog.objects.filter(
                    account=account,
                    action=SubscriptionLog.Action.WAITING_ACTIVATION,
                )
                .order_by("-created_at")
                .first()
            )
            if waiting_log:
                days_waiting = (today - waiting_log.created_at.date()).days
                if days_waiting >= self._waiting_days(account):
                    self.start_dunning(account)
                    actions.append(
                        f"{account.handle}: WAITING_ACTIVATION → DUNNING "
                        f"({days_waiting}d waiting)"
                    )

        elif status == SaaSAccount.Status.DUNNING:
            dunning_log = (
                SubscriptionLog.objects.filter(
                    account=account,
                    action=SubscriptionLog.Action.DUNNING_STARTED,
                )
                .order_by("-created_at")
                .first()
            )
            if dunning_log:
                days_dunning = (today - dunning_log.created_at.date()).days
                if days_dunning >= self._dunning_days(account):
                    self.terminate(
                        account,
                        reason=f"Dunning window exhausted after {days_dunning}d",
                    )
                    actions.append(
                        f"{account.handle}: DUNNING → TERMINATED "
                        f"({days_dunning}d dunning)"
                    )

        return actions

    # ------------------------------------------------------------------
    # Daily runner — called by the management command
    # ------------------------------------------------------------------

    def run(self, today: date | None = None) -> list[str]:
        """
        Process every non-terminated account.
        Returns the full list of action strings taken.
        """
        today = today or timezone.now().date()
        all_actions: list[str] = []

        accounts = SaaSAccount.objects.exclude(
            status=SaaSAccount.Status.TERMINATED
        ).select_related("plan")

        for account in accounts:
            all_actions.extend(self.advance_account(account, today))

        return all_actions
