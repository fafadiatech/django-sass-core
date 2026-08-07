"""
Reusable queryset and manager for tenant-scoped product models.

Product apps import TenantManager and assign it as their model's default
manager.  All queries are then scoped per-account via `.for_account()`,
making the tenancy boundary explicit at every call site.

Usage in a product model:

    from saas_core.managers import TenantManager

    class Todo(models.Model):
        account = models.ForeignKey(SaaSAccount, on_delete=models.CASCADE)
        title   = models.CharField(max_length=255)

        objects = TenantManager()

Usage in views:

    # Returns only this account's todos
    todos = Todo.objects.for_account(request.saas_account)

    # Chains with regular queryset methods
    open_todos = Todo.objects.for_account(request.saas_account).filter(done=False)
"""

from django.db import models


class TenantQuerySet(models.QuerySet):
    def for_account(self, account):
        """Return only rows whose ``account`` FK matches *account*."""
        return self.filter(account=account)


class TenantManager(models.Manager):
    def get_queryset(self):
        return TenantQuerySet(self.model, using=self._db)

    def for_account(self, account):
        """
        Shortcut for ``Model.objects.for_account(account)``.
        Equivalent to ``Model.objects.filter(account=account)``.
        """
        return self.get_queryset().for_account(account)
