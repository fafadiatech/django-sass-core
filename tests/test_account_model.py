"""
Tests for SaaSAccount model methods:
  - is_subscription_active()
  - seats_in_use property
  - get_admin_emails()
"""

import datetime

from django.test import TestCase
from django.utils import timezone

from saas_core.models.account import SaaSAccount
from saas_core.models.membership import Membership
from tests.helpers import make_account, make_membership, make_user


class IsSubscriptionActiveTests(TestCase):
    def _account(self, status, **kwargs):
        return make_account(status=status, **kwargs)

    def test_trial_with_future_trial_end_is_active(self):
        account = self._account(SaaSAccount.Status.TRIAL)
        account.trial_end = timezone.now().date() + datetime.timedelta(days=1)
        account.save()
        self.assertTrue(account.is_subscription_active())

    def test_trial_with_past_trial_end_is_inactive(self):
        account = self._account(SaaSAccount.Status.TRIAL)
        account.trial_end = timezone.now().date() - datetime.timedelta(days=1)
        account.save()
        self.assertFalse(account.is_subscription_active())

    def test_trial_with_no_trial_end_is_active(self):
        account = self._account(SaaSAccount.Status.TRIAL)
        account.trial_end = None
        account.save()
        self.assertTrue(account.is_subscription_active())

    def test_active_with_future_period_end_is_active(self):
        account = self._account(SaaSAccount.Status.ACTIVE)
        account.period_end = timezone.now().date() + datetime.timedelta(days=1)
        account.save()
        self.assertTrue(account.is_subscription_active())

    def test_active_with_past_period_end_is_inactive(self):
        account = self._account(SaaSAccount.Status.ACTIVE)
        account.period_end = timezone.now().date() - datetime.timedelta(days=1)
        account.save()
        self.assertFalse(account.is_subscription_active())

    def test_waiting_activation_is_inactive(self):
        account = self._account(SaaSAccount.Status.WAITING_ACTIVATION)
        self.assertFalse(account.is_subscription_active())

    def test_dunning_is_inactive(self):
        account = self._account(SaaSAccount.Status.DUNNING)
        self.assertFalse(account.is_subscription_active())

    def test_terminated_is_inactive(self):
        account = self._account(SaaSAccount.Status.TERMINATED)
        self.assertFalse(account.is_subscription_active())


class SeatsInUseTests(TestCase):
    def test_counts_active_memberships_only(self):
        account = make_account()
        user1 = make_user()
        user2 = make_user()
        user3 = make_user()
        make_membership(user1, account, is_active=True)
        make_membership(user2, account, is_active=True)
        make_membership(user3, account, is_active=False)
        self.assertEqual(account.seats_in_use, 2)

    def test_no_memberships_returns_zero(self):
        account = make_account()
        self.assertEqual(account.seats_in_use, 0)

    def test_inactive_memberships_not_counted(self):
        account = make_account()
        user = make_user()
        make_membership(user, account, is_active=False)
        self.assertEqual(account.seats_in_use, 0)


class GetAdminEmailsTests(TestCase):
    def test_returns_admin_emails(self):
        account = make_account(contact_email="contact@acme.com")
        user = make_user(email="admin@acme.com")
        make_membership(user, account, role=Membership.Role.ADMIN)
        emails = account.get_admin_emails()
        self.assertIn("admin@acme.com", emails)

    def test_excludes_member_role_users(self):
        account = make_account(contact_email="contact@acme.com")
        user = make_user(email="member@acme.com")
        make_membership(user, account, role=Membership.Role.MEMBER)
        emails = account.get_admin_emails()
        self.assertNotIn("member@acme.com", emails)

    def test_excludes_inactive_memberships(self):
        account = make_account(contact_email="contact@acme.com")
        user = make_user(email="inactive@acme.com")
        make_membership(user, account, role=Membership.Role.ADMIN, is_active=False)
        emails = account.get_admin_emails()
        self.assertNotIn("inactive@acme.com", emails)

    def test_falls_back_to_contact_email_when_no_admins(self):
        account = make_account(contact_email="contact@acme.com")
        emails = account.get_admin_emails()
        self.assertEqual(emails, ["contact@acme.com"])
