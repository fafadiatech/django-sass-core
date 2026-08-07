from django.db import models


class Feature(models.Model):
    key = models.SlugField(max_length=100, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return self.name


class Plan(models.Model):
    class Tier(models.TextChoices):
        STARTER = "starter", "Starter"
        GROWTH = "growth", "Growth"
        ENTERPRISE = "enterprise", "Enterprise"

    class Interval(models.TextChoices):
        QUARTERLY = "quarterly", "Quarterly"
        YEARLY = "yearly", "Yearly"

    name = models.CharField(max_length=200)
    tier = models.CharField(max_length=20, choices=Tier.choices)
    interval = models.CharField(max_length=20, choices=Interval.choices)
    price_per_seat = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)
    features = models.ManyToManyField(Feature, through="PlanFeature", blank=True)

    class Meta:
        unique_together = [("tier", "interval")]
        ordering = ["tier", "interval"]

    def __str__(self):
        return self.name


class PlanFeature(models.Model):
    plan = models.ForeignKey(
        Plan, on_delete=models.CASCADE, related_name="plan_features"
    )
    feature = models.ForeignKey(
        Feature, on_delete=models.CASCADE, related_name="plan_features"
    )
    is_enabled = models.BooleanField(default=True)
    limit = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Numeric cap for this feature on this plan. Null = unlimited.",
    )

    class Meta:
        unique_together = [("plan", "feature")]

    def __str__(self):
        return f"{self.plan} / {self.feature}"
