"""
Tests for BillingManager.

NotificationManager is replaced with a MagicMock on each BillingManager
instance so no real emails are sent and we can assert on the calls.
"""

import datetime
from decimal import Decimal
from unittest.mock import MagicMock

from django.test import TestCase
from django.utils import timezone

from saas_core import constants
from saas_core.lifecycle import BillingManager
from saas_core.models.account import SaaSAccount
from saas_core.models.billing import Invoice, SubscriptionLog
from saas_core.models.plan import Plan
from tests.helpers import (
    make_account,
    make_invoice,
    make_plan,
    make_user,
)


def _billing():
    """Return a BillingManager with a MagicMock notification_manager."""
    b = BillingManager()
    b.notification_manager = MagicMock()
    return b


def _today():
    return timezone.now().date()


# ---------------------------------------------------------------------------
# start_trial
# ---------------------------------------------------------------------------


class StartTrialTests(TestCase):
    def test_sets_status_to_trial(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=None, status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_trial(account, plan)

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.TRIAL)

    def test_sets_trial_start_to_today(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=None, status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_trial(account, plan)

        account.refresh_from_db()
        self.assertEqual(account.trial_start, _today())

    def test_sets_trial_end_to_trial_days_from_today(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=None, status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_trial(account, plan)

        account.refresh_from_db()
        expected_end = _today() + datetime.timedelta(days=constants.TRIAL_DAYS)
        self.assertEqual(account.trial_end, expected_end)

    def test_creates_trial_started_log(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=None, status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_trial(account, plan)

        self.assertTrue(
            SubscriptionLog.objects.filter(
                account=account, action=SubscriptionLog.Action.TRIAL_STARTED
            ).exists()
        )

    def test_calls_send_trial_started(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=None, status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_trial(account, plan)

        billing.notification_manager.send_trial_started.assert_called_once_with(account)

    def test_idempotent_does_not_create_duplicate_log(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=None, status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_trial(account, plan)
        billing.start_trial(account, plan)  # second call

        log_count = SubscriptionLog.objects.filter(
            account=account, action=SubscriptionLog.Action.TRIAL_STARTED
        ).count()
        self.assertEqual(log_count, 1)

    def test_idempotent_does_not_call_email_twice(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=None, status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_trial(account, plan)
        billing.start_trial(account, plan)

        billing.notification_manager.send_trial_started.assert_called_once()


# ---------------------------------------------------------------------------
# create_subscription_invoice
# ---------------------------------------------------------------------------


class CreateSubscriptionInvoiceTests(TestCase):
    def test_creates_invoice_with_open_status(self):
        billing = _billing()
        plan = make_plan(price_per_seat=Decimal("100.00"))
        account = make_account(plan=plan)

        invoice = billing.create_subscription_invoice(account, plan, seats=3)

        self.assertEqual(invoice.status, Invoice.Status.OPEN)

    def test_amount_equals_seats_times_price(self):
        billing = _billing()
        plan = make_plan(price_per_seat=Decimal("100.00"))
        account = make_account(plan=plan)

        invoice = billing.create_subscription_invoice(account, plan, seats=3)

        self.assertEqual(invoice.amount, Decimal("300.00"))

    def test_tax_amount_rounded_correctly(self):
        billing = _billing()
        plan = make_plan(price_per_seat=Decimal("100.00"))
        account = make_account(plan=plan)

        invoice = billing.create_subscription_invoice(account, plan, seats=3)

        expected_tax = (Decimal("300.00") * constants.TAX_RATE).quantize(
            Decimal("0.01")
        )
        self.assertEqual(invoice.tax_amount, expected_tax)

    def test_total_amount_equals_amount_plus_tax(self):
        billing = _billing()
        plan = make_plan(price_per_seat=Decimal("100.00"))
        account = make_account(plan=plan)

        invoice = billing.create_subscription_invoice(account, plan, seats=3)

        self.assertEqual(invoice.total_amount, invoice.amount + invoice.tax_amount)

    def test_creates_invoice_created_log(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan)

        billing.create_subscription_invoice(account, plan, seats=2)

        self.assertTrue(
            SubscriptionLog.objects.filter(
                account=account, action=SubscriptionLog.Action.INVOICE_CREATED
            ).exists()
        )


# ---------------------------------------------------------------------------
# activate_from_invoice
# ---------------------------------------------------------------------------


class ActivateFromInvoiceTests(TestCase):
    def test_sets_invoice_status_to_paid(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan)
        invoice = make_invoice(account, plan)

        billing.activate_from_invoice(invoice)

        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.PAID)

    def test_sets_paid_at(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan)
        invoice = make_invoice(account, plan)

        billing.activate_from_invoice(invoice)

        invoice.refresh_from_db()
        self.assertIsNotNone(invoice.paid_at)

    def test_sets_account_status_to_active(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan)
        invoice = make_invoice(account, plan, interval=Invoice.Interval.QUARTERLY)

        billing.activate_from_invoice(invoice)

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.ACTIVE)

    def test_sets_period_end_for_quarterly_invoice(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan)
        invoice = make_invoice(account, plan, interval=Invoice.Interval.QUARTERLY)

        billing.activate_from_invoice(invoice)

        account.refresh_from_db()
        expected_end = _today() + datetime.timedelta(days=constants.QUARTERLY_DAYS)
        self.assertEqual(account.period_end, expected_end)

    def test_sets_period_end_for_yearly_invoice(self):
        billing = _billing()
        plan = make_plan(tier=Plan.Tier.GROWTH, interval=Plan.Interval.YEARLY)
        account = make_account(plan=plan)
        invoice = make_invoice(account, plan, interval=Invoice.Interval.YEARLY)

        billing.activate_from_invoice(invoice)

        account.refresh_from_db()
        expected_end = _today() + datetime.timedelta(days=constants.YEARLY_DAYS)
        self.assertEqual(account.period_end, expected_end)

    def test_updates_seat_limit(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan)
        invoice = make_invoice(account, plan, seats=10)

        billing.activate_from_invoice(invoice)

        account.refresh_from_db()
        self.assertEqual(account.seat_limit, 10)

    def test_creates_invoice_paid_and_activated_logs(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan)
        invoice = make_invoice(account, plan)

        billing.activate_from_invoice(invoice)

        self.assertTrue(
            SubscriptionLog.objects.filter(
                account=account, action=SubscriptionLog.Action.INVOICE_PAID
            ).exists()
        )
        self.assertTrue(
            SubscriptionLog.objects.filter(
                account=account, action=SubscriptionLog.Action.ACTIVATED
            ).exists()
        )

    def test_calls_send_subscription_purchased(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan)
        invoice = make_invoice(account, plan)

        billing.activate_from_invoice(invoice)

        billing.notification_manager.send_subscription_purchased.assert_called_once_with(
            account
        )

    def test_renewal_extends_from_existing_period_end(self):
        """When account is ACTIVE with time remaining, extend from current period_end."""
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan, status=SaaSAccount.Status.ACTIVE)
        future_end = _today() + datetime.timedelta(days=30)
        account.period_end = future_end
        account.period_start = _today()
        account.save()
        invoice = make_invoice(account, plan, interval=Invoice.Interval.QUARTERLY)

        billing.activate_from_invoice(invoice)

        account.refresh_from_db()
        expected_end = future_end + datetime.timedelta(days=constants.QUARTERLY_DAYS)
        self.assertEqual(account.period_end, expected_end)

    def test_idempotent_when_invoice_already_paid(self):
        billing = _billing()
        plan = make_plan()
        account = make_account(plan=plan)
        invoice = make_invoice(account, plan, status=Invoice.Status.PAID)

        billing.activate_from_invoice(invoice)

        # No new ACTIVATED log should be created for an already-paid invoice
        billing.notification_manager.send_subscription_purchased.assert_not_called()


# ---------------------------------------------------------------------------
# move_to_waiting_activation
# ---------------------------------------------------------------------------


class MoveToWaitingActivationTests(TestCase):
    def test_sets_status_to_waiting_activation(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.TRIAL)

        billing.move_to_waiting_activation(account)

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.WAITING_ACTIVATION)

    def test_creates_waiting_activation_log(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.TRIAL)

        billing.move_to_waiting_activation(account)

        self.assertTrue(
            SubscriptionLog.objects.filter(
                account=account, action=SubscriptionLog.Action.WAITING_ACTIVATION
            ).exists()
        )

    def test_trial_origin_calls_send_trial_expired(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.TRIAL)
        account.period_end = None  # trial origin
        account.save()

        billing.move_to_waiting_activation(account)

        billing.notification_manager.send_trial_expired.assert_called_once_with(account)
        billing.notification_manager.send_subscription_expired.assert_not_called()

    def test_paid_origin_calls_send_subscription_expired(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.ACTIVE)
        account.period_end = _today() - datetime.timedelta(days=1)
        account.save()

        billing.move_to_waiting_activation(account)

        billing.notification_manager.send_subscription_expired.assert_called_once_with(
            account
        )
        billing.notification_manager.send_trial_expired.assert_not_called()

    def test_idempotent_when_already_waiting(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.move_to_waiting_activation(account)

        # No email should fire on a no-op call
        billing.notification_manager.send_trial_expired.assert_not_called()
        billing.notification_manager.send_subscription_expired.assert_not_called()


# ---------------------------------------------------------------------------
# start_dunning
# ---------------------------------------------------------------------------


class StartDunningTests(TestCase):
    def test_sets_status_to_dunning(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_dunning(account)

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.DUNNING)

    def test_creates_dunning_started_log(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_dunning(account)

        self.assertTrue(
            SubscriptionLog.objects.filter(
                account=account, action=SubscriptionLog.Action.DUNNING_STARTED
            ).exists()
        )

    def test_calls_send_dunning_notice(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.WAITING_ACTIVATION)

        billing.start_dunning(account)

        billing.notification_manager.send_dunning_notice.assert_called_once_with(
            account
        )

    def test_idempotent_when_already_dunning(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.DUNNING)

        billing.start_dunning(account)

        billing.notification_manager.send_dunning_notice.assert_not_called()


# ---------------------------------------------------------------------------
# terminate
# ---------------------------------------------------------------------------


class TerminateTests(TestCase):
    def test_sets_status_to_terminated(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.DUNNING)

        billing.terminate(account)

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.TERMINATED)

    def test_creates_terminated_log_with_reason(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.DUNNING)

        billing.terminate(account, reason="test reason")

        log = SubscriptionLog.objects.filter(
            account=account, action=SubscriptionLog.Action.TERMINATED
        ).first()
        self.assertIsNotNone(log)
        self.assertIn("test reason", log.note)

    def test_calls_send_account_terminated(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.DUNNING)

        billing.terminate(account)

        billing.notification_manager.send_account_terminated.assert_called_once_with(
            account
        )

    def test_sends_termination_approval_to_staff(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.DUNNING)
        make_user(is_staff=True, email="ops@platform.com")

        billing.terminate(account)

        billing.notification_manager.send_termination_approval_requested.assert_called_once()
        call_args = (
            billing.notification_manager.send_termination_approval_requested.call_args
        )
        self.assertIn("ops@platform.com", call_args[0][1])

    def test_no_approval_email_when_no_staff_users(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.DUNNING)
        # Ensure no staff users exist
        from django.contrib.auth import get_user_model

        get_user_model().objects.filter(is_staff=True).delete()

        billing.terminate(account)

        billing.notification_manager.send_termination_approval_requested.assert_not_called()

    def test_idempotent_when_already_terminated(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.TERMINATED)

        billing.terminate(account)

        billing.notification_manager.send_account_terminated.assert_not_called()


# ---------------------------------------------------------------------------
# _came_from_trial / _waiting_days / _dunning_days
# ---------------------------------------------------------------------------


class HelperMethodTests(TestCase):
    def test_came_from_trial_true_when_period_end_is_none(self):
        billing = _billing()
        account = make_account()
        account.period_end = None
        self.assertTrue(billing._came_from_trial(account))

    def test_came_from_trial_false_when_period_end_is_set(self):
        billing = _billing()
        account = make_account()
        account.period_end = _today() + datetime.timedelta(days=30)
        self.assertFalse(billing._came_from_trial(account))

    def test_waiting_days_trial_origin(self):
        billing = _billing()
        account = make_account()
        account.period_end = None
        self.assertEqual(billing._waiting_days(account), constants.TRIAL_WAITING_DAYS)

    def test_waiting_days_paid_origin(self):
        billing = _billing()
        account = make_account()
        account.period_end = _today()
        self.assertEqual(
            billing._waiting_days(account), constants.SUBSCRIPTION_WAITING_DAYS
        )

    def test_dunning_days_trial_origin(self):
        billing = _billing()
        account = make_account()
        account.period_end = None
        self.assertEqual(billing._dunning_days(account), constants.TRIAL_DUNNING_DAYS)

    def test_dunning_days_paid_origin(self):
        billing = _billing()
        account = make_account()
        account.period_end = _today()
        self.assertEqual(
            billing._dunning_days(account), constants.SUBSCRIPTION_DUNNING_DAYS
        )


# ---------------------------------------------------------------------------
# advance_account
# ---------------------------------------------------------------------------


class AdvanceAccountTests(TestCase):
    def _log_waiting(self, account, days_ago):
        """Plant a WAITING_ACTIVATION log as if it happened *days_ago* days ago."""
        import datetime

        from django.utils import timezone

        log = SubscriptionLog.objects.create(
            account=account,
            action=SubscriptionLog.Action.WAITING_ACTIVATION,
        )
        # Force the created_at to the past
        past = timezone.now() - datetime.timedelta(days=days_ago)
        SubscriptionLog.objects.filter(pk=log.pk).update(created_at=past)
        return log

    def _log_dunning(self, account, days_ago):
        """Plant a DUNNING_STARTED log as if it happened *days_ago* days ago."""
        import datetime

        from django.utils import timezone

        log = SubscriptionLog.objects.create(
            account=account,
            action=SubscriptionLog.Action.DUNNING_STARTED,
        )
        past = timezone.now() - datetime.timedelta(days=days_ago)
        SubscriptionLog.objects.filter(pk=log.pk).update(created_at=past)
        return log

    # Trial transitions

    def test_trial_expired_transitions_to_waiting_activation(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.TRIAL)
        account.trial_end = _today() - datetime.timedelta(days=1)
        account.save()

        actions = billing.advance_account(account, _today())

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.WAITING_ACTIVATION)
        self.assertTrue(any("WAITING_ACTIVATION" in a for a in actions))

    def test_trial_expiring_soon_sends_notice(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.TRIAL)
        account.trial_end = _today() + datetime.timedelta(
            days=3
        )  # within EXPIRING_SOON_DAYS
        account.save()
        billing.notification_manager.send_trial_expiring.return_value = True

        billing.advance_account(account, _today())

        billing.notification_manager.send_trial_expiring.assert_called_once_with(
            account
        )

    def test_trial_no_condition_no_action(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.TRIAL)
        account.trial_end = _today() + datetime.timedelta(days=30)
        account.save()

        actions = billing.advance_account(account, _today())

        self.assertEqual(actions, [])

    # Active transitions

    def test_active_period_expired_transitions_to_waiting_activation(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.ACTIVE)
        account.period_end = _today() - datetime.timedelta(days=1)
        account.period_start = _today() - datetime.timedelta(days=91)
        account.save()

        actions = billing.advance_account(account, _today())

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.WAITING_ACTIVATION)
        self.assertTrue(any("WAITING_ACTIVATION" in a for a in actions))

    def test_active_expiring_soon_sends_notice(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.ACTIVE)
        account.period_end = _today() + datetime.timedelta(days=3)
        account.period_start = _today() - datetime.timedelta(days=87)
        account.save()
        billing.notification_manager.send_expiring_soon.return_value = True

        billing.advance_account(account, _today())

        billing.notification_manager.send_expiring_soon.assert_called_once_with(account)

    # Waiting activation → dunning

    def test_waiting_trial_origin_graduates_to_dunning_after_threshold(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.WAITING_ACTIVATION)
        account.period_end = None  # trial origin → TRIAL_WAITING_DAYS threshold
        account.save()
        self._log_waiting(account, days_ago=constants.TRIAL_WAITING_DAYS)

        actions = billing.advance_account(account, _today())

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.DUNNING)
        self.assertTrue(any("DUNNING" in a for a in actions))

    def test_waiting_paid_origin_graduates_to_dunning_after_threshold(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.WAITING_ACTIVATION)
        account.period_end = _today() - datetime.timedelta(days=30)  # paid origin
        account.save()
        self._log_waiting(account, days_ago=constants.SUBSCRIPTION_WAITING_DAYS)

        billing.advance_account(account, _today())

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.DUNNING)

    def test_waiting_no_log_does_not_graduate(self):
        """Guard: no WAITING_ACTIVATION log → do nothing."""
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.WAITING_ACTIVATION)

        actions = billing.advance_account(account, _today())

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.WAITING_ACTIVATION)
        self.assertEqual(actions, [])

    # Dunning → terminated

    def test_dunning_trial_origin_terminates_after_threshold(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.DUNNING)
        account.period_end = None  # trial origin
        account.save()
        self._log_dunning(account, days_ago=constants.TRIAL_DUNNING_DAYS)

        actions = billing.advance_account(account, _today())

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.TERMINATED)
        self.assertTrue(any("TERMINATED" in a for a in actions))

    def test_dunning_paid_origin_terminates_after_threshold(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.DUNNING)
        account.period_end = _today() - datetime.timedelta(days=60)  # paid origin
        account.save()
        self._log_dunning(account, days_ago=constants.SUBSCRIPTION_DUNNING_DAYS)

        billing.advance_account(account, _today())

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.TERMINATED)


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


class RunTests(TestCase):
    def test_run_processes_non_terminated_accounts(self):
        billing = _billing()
        account = make_account(status=SaaSAccount.Status.TRIAL)
        account.trial_end = _today() - datetime.timedelta(days=1)
        account.save()

        billing.run(today=_today())

        account.refresh_from_db()
        self.assertEqual(account.status, SaaSAccount.Status.WAITING_ACTIVATION)

    def test_run_skips_terminated_accounts(self):
        billing = _billing()
        make_account(status=SaaSAccount.Status.TERMINATED)

        all_actions = billing.run(today=_today())

        # The terminated account should not produce any actions
        self.assertEqual(all_actions, [])

    def test_run_returns_aggregated_action_strings(self):
        billing = _billing()
        account1 = make_account(handle="biz1", status=SaaSAccount.Status.TRIAL)
        account1.trial_end = _today() - datetime.timedelta(days=1)
        account1.save()

        account2 = make_account(handle="biz2", status=SaaSAccount.Status.TRIAL)
        account2.trial_end = _today() - datetime.timedelta(days=1)
        account2.save()

        all_actions = billing.run(today=_today())

        self.assertEqual(len(all_actions), 2)
