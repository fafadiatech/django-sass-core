"""
TenantModel — abstract base class for all product models that belong to a tenant.

Extend this instead of ``models.Model`` to get:

  - ``account``   ForeignKey to SaaSAccount (CASCADE delete)
  - ``objects``   TenantManager with ``.for_account(account)``

Usage:

    # todos/models.py
    from saas_core.models import TenantModel

    class Todo(TenantModel):
        title = models.CharField(max_length=255)
        done  = models.BooleanField(default=False)

Querying:

    Todo.objects.for_account(request.saas_account)
    Todo.objects.for_account(request.saas_account).filter(done=False)

The reverse accessor on SaaSAccount is ``<modelname>_set`` (e.g.
``account.todo_set``).  Override the ``account`` field in the subclass to
set a custom ``related_name``.
"""

from django.db import models

from saas_core.managers import TenantManager
from saas_core.models.account import SaaSAccount


class TenantModel(models.Model):
    """
    Abstract base for tenant-scoped product models.

    Provides the ``account`` FK and ``TenantManager`` so subclasses never
    forget either.  The ``related_name`` uses Django's ``%(class)s``
    interpolation so each concrete subclass gets a unique reverse accessor
    on ``SaaSAccount`` without clashes.
    """

    account = models.ForeignKey(
        SaaSAccount,
        on_delete=models.CASCADE,
        related_name="%(class)s_set",
    )

    objects = TenantManager()

    class Meta:
        abstract = True
