from django.contrib import admin, messages

from saas_core.lifecycle import BillingManager
from saas_core.models.billing import Invoice, SubscriptionLog
from saas_core.models.plan import Plan

_billing = BillingManager()


class InvoicePlanTierFilter(admin.SimpleListFilter):
    title = "plan tier"
    parameter_name = "plan_tier"

    def lookups(self, request, model_admin):
        return Plan.Tier.choices

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(plan__tier=self.value())
        return queryset


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = [
        "pk",
        "account",
        "plan",
        "seats",
        "total_amount",
        "status",
        "interval",
        "period_start",
        "period_end",
        "created_at",
        "paid_at",
    ]
    list_filter = ["status", "interval", InvoicePlanTierFilter]
    search_fields = ["account__handle"]
    readonly_fields = ["created_at", "paid_at", "amount", "tax_amount", "total_amount"]
    actions = ["mark_as_paid"]

    @admin.action(description="Mark selected invoices as Paid (activates subscription)")
    def mark_as_paid(self, request, queryset):
        activated = 0
        skipped = 0
        for invoice in queryset.select_related("account", "plan"):
            if invoice.status == Invoice.Status.PAID:
                skipped += 1
                continue
            _billing.activate_from_invoice(invoice)
            activated += 1

        if activated:
            self.message_user(
                request,
                f"{activated} invoice(s) marked as paid and subscription(s) activated.",
                messages.SUCCESS,
            )
        if skipped:
            self.message_user(
                request,
                f"{skipped} invoice(s) were already paid and were skipped.",
                messages.WARNING,
            )


@admin.register(SubscriptionLog)
class SubscriptionLogAdmin(admin.ModelAdmin):
    list_display = ["created_at", "account", "action", "note"]
    list_filter = ["action"]
    search_fields = ["account__handle", "note"]
    readonly_fields = ["account", "action", "note", "created_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
