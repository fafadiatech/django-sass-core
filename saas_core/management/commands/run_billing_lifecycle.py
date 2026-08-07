"""
Daily billing lifecycle runner.

Cron suggestion:
    0 1 * * * /path/to/venv/bin/python manage.py run_billing_lifecycle

Delegates all logic to BillingManager.run().  The command itself is
responsible only for output formatting and the --dry-run preview.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from saas_core import constants
from saas_core.lifecycle import BillingManager
from saas_core.models.account import SaaSAccount
from saas_core.models.billing import SubscriptionLog


class Command(BaseCommand):
    help = "Advance subscription lifecycle states for all non-terminated accounts."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print what would happen without making any changes.",
        )

    def handle(self, *args, **options):
        dry_run: bool = options["dry_run"]
        today = timezone.now().date()

        self.stdout.write(
            self.style.MIGRATE_HEADING(
                f"[run_billing_lifecycle] date={today}  dry_run={dry_run}"
            )
        )

        accounts = SaaSAccount.objects.exclude(
            status=SaaSAccount.Status.TERMINATED
        ).select_related("plan")

        total = accounts.count()
        self.stdout.write(f"Processing {total} non-terminated account(s)…\n")

        if dry_run:
            for account in accounts:
                self._dry_run_account(account, today)
            self.stdout.write(
                self.style.WARNING("Dry run complete — no changes written.")
            )
            return

        billing = BillingManager()
        all_actions = billing.run(today=today)

        if all_actions:
            for action in all_actions:
                self.stdout.write(self.style.SUCCESS(f"  ✓ {action}"))
        else:
            self.stdout.write("  No state changes required today.")

        self.stdout.write(self.style.SUCCESS("Done."))

    def _dry_run_account(self, account: SaaSAccount, today) -> None:
        status = account.status
        handle = account.handle
        billing = BillingManager()

        if status == SaaSAccount.Status.TRIAL:
            if account.trial_end and account.trial_end < today:
                self.stdout.write(f"  [DRY] {handle}: TRIAL → WAITING_ACTIVATION")
            elif (
                account.trial_end
                and (account.trial_end - today).days <= constants.EXPIRING_SOON_DAYS
            ):
                self.stdout.write(f"  [DRY] {handle}: would send trial-expiring email")

        elif status == SaaSAccount.Status.ACTIVE:
            if account.period_end and account.period_end < today:
                self.stdout.write(f"  [DRY] {handle}: ACTIVE → WAITING_ACTIVATION")
            elif (
                account.period_end
                and (account.period_end - today).days <= constants.EXPIRING_SOON_DAYS
            ):
                self.stdout.write(f"  [DRY] {handle}: would send expiring-soon email")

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
                threshold = billing._waiting_days(account)
                if days_waiting >= threshold:
                    origin = "trial" if billing._came_from_trial(account) else "paid"
                    self.stdout.write(
                        f"  [DRY] {handle}: WAITING_ACTIVATION → DUNNING "
                        f"({days_waiting}d waiting, {origin} origin, threshold={threshold}d)"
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
                threshold = billing._dunning_days(account)
                if days_dunning >= threshold:
                    origin = "trial" if billing._came_from_trial(account) else "paid"
                    self.stdout.write(
                        f"  [DRY] {handle}: DUNNING → TERMINATED "
                        f"({days_dunning}d dunning, {origin} origin, threshold={threshold}d)"
                    )
