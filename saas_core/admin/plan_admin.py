from django.contrib import admin

from saas_core.models.plan import Feature, Plan, PlanFeature


class PlanFeatureInline(admin.TabularInline):
    model = PlanFeature
    extra = 1
    autocomplete_fields = ["feature"]


@admin.register(Feature)
class FeatureAdmin(admin.ModelAdmin):
    list_display = ["key", "name", "description"]
    search_fields = ["key", "name"]
    ordering = ["key"]


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ["name", "tier", "interval", "price_per_seat", "is_active"]
    list_filter = ["tier", "interval", "is_active"]
    search_fields = ["name"]
    inlines = [PlanFeatureInline]
