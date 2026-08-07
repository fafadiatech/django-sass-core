"""
Tests for TenantModel, TenantManager, and TenantQuerySet.

A transient Todo model that extends TenantModel is created for the duration of
the test class and dropped in tearDownClass.  Using TenantModel as the base
demonstrates that inheriting from it provides the account FK and for_account()
manager without any manual wiring.
"""

from django.db import connection
from django.db import models as db_models
from django.test import TestCase
from django.test.utils import isolate_apps

from saas_core.models import TenantModel
from tests.helpers import make_account


@isolate_apps("saas_core")
class TenantModelTests(TestCase):
    Todo = None

    @classmethod
    def setUpClass(cls):
        # Define and create the transient table BEFORE TestCase enters its
        # transaction savepoint, because SQLite cannot alter schema inside an
        # active atomic() block while FK checks are enabled.
        class Todo(TenantModel):
            title = db_models.CharField(max_length=255)

            class Meta:
                app_label = "saas_core"

        cls.Todo = Todo

        connection.disable_constraint_checking()
        try:
            with connection.schema_editor() as se:
                se.create_model(Todo)
        finally:
            connection.enable_constraint_checking()

        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        connection.disable_constraint_checking()
        try:
            with connection.schema_editor() as se:
                se.delete_model(cls.Todo)
        finally:
            connection.enable_constraint_checking()

    def setUp(self):
        self.account_a = make_account(handle="tenant-a")
        self.account_b = make_account(handle="tenant-b")

        self.Todo.objects.create(account=self.account_a, title="Task for A")
        self.Todo.objects.create(account=self.account_a, title="Another A task")
        self.Todo.objects.create(account=self.account_b, title="Task for B")

    # ------------------------------------------------------------------
    # TenantModel provides account FK automatically
    # ------------------------------------------------------------------

    def test_account_fk_is_present(self):
        todo = self.Todo.objects.create(account=self.account_a, title="FK check")
        self.assertEqual(todo.account, self.account_a)

    def test_account_fk_uses_class_name_in_related_name(self):
        # The reverse accessor is <classname>_set on SaaSAccount.
        accessor = "todo_set"
        self.assertTrue(
            hasattr(self.account_a, accessor),
            f"SaaSAccount has no attribute '{accessor}' — related_name interpolation broken",
        )

    # ------------------------------------------------------------------
    # TenantQuerySet.for_account
    # ------------------------------------------------------------------

    def test_for_account_returns_only_account_rows(self):
        qs = self.Todo.objects.get_queryset().for_account(self.account_a)
        self.assertEqual(qs.count(), 2)
        for todo in qs:
            self.assertEqual(todo.account_id, self.account_a.pk)

    def test_for_account_excludes_other_tenant(self):
        qs = self.Todo.objects.get_queryset().for_account(self.account_a)
        titles = list(qs.values_list("title", flat=True))
        self.assertNotIn("Task for B", titles)

    def test_for_account_chains_with_filter(self):
        self.Todo.objects.create(account=self.account_a, title="Done task")
        qs = (
            self.Todo.objects.get_queryset()
            .for_account(self.account_a)
            .filter(title__startswith="Task")
        )
        self.assertEqual(qs.count(), 1)
        self.assertEqual(qs.first().title, "Task for A")

    # ------------------------------------------------------------------
    # TenantManager shortcut
    # ------------------------------------------------------------------

    def test_manager_for_account_returns_correct_rows(self):
        qs = self.Todo.objects.for_account(self.account_b)
        self.assertEqual(qs.count(), 1)
        self.assertEqual(qs.first().title, "Task for B")

    def test_manager_for_account_isolates_tenants(self):
        qs_a = self.Todo.objects.for_account(self.account_a)
        qs_b = self.Todo.objects.for_account(self.account_b)
        self.assertNotEqual(qs_a.count(), qs_b.count())
