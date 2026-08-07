from django.contrib import admin

from saas_core.models.account import AccountAddon, SaaSAccount
from saas_core.models.membership import Membership


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0
    fields = ["user", "role", "is_active", "joined_at"]
    readonly_fields = ["joined_at"]
    autocomplete_fields = ["user"]


class AccountAddonInline(admin.TabularInline):
    model = AccountAddon
    extra = 0
    autocomplete_fields = ["feature"]


@admin.register(SaaSAccount)
class SaaSAccountAdmin(admin.ModelAdmin):
    list_display = [
        "handle",
        "display_name",
        "status",
        "plan",
        "seat_limit",
        "seats_in_use_display",
        "trial_end",
        "period_end",
        "created_at",
    ]
    list_filter = ["status", "plan__tier"]
    search_fields = ["handle", "display_name", "contact_email"]
    readonly_fields = ["created_at", "seats_in_use_display"]
    inlines = [MembershipInline, AccountAddonInline]
    fieldsets = [
        (
            "Identity",
            {"fields": ["handle", "display_name", "contact_email", "timezone"]},
        ),
        (
            "Subscription",
            {
                "fields": [
                    "status",
                    "plan",
                    "seat_limit",
                    "seats_in_use_display",
                    "trial_start",
                    "trial_end",
                    "period_start",
                    "period_end",
                ]
            },
        ),
        ("Meta", {"fields": ["created_at"]}),
    ]

    @admin.display(description="Seats in use")
    def seats_in_use_display(self, obj):
        return obj.seats_in_use


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "account", "role", "is_active", "joined_at"]
    list_filter = ["role", "is_active"]
    search_fields = ["user__username", "user__email", "account__handle"]
    autocomplete_fields = ["user", "account"]
