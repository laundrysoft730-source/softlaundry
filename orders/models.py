
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class Branch(models.Model):
    name = models.CharField(max_length=150)
    code = models.SlugField(max_length=60, unique=True)
    password_hash = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class StaffAccount(models.Model):
    class Role(models.TextChoices):
        STAFF = "STAFF", "Staff"
        ADMIN = "ADMIN", "Admin"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_account",
    )
    full_name = models.CharField(max_length=150)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.STAFF,
    )
    code_used = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} ({self.user.username})"


class GarmentItem(models.Model):
    name = models.CharField(max_length=120, unique=True)

    washing_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    ironing_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    wash_iron_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    starching_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    starching_iron_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    starching_wash_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class BranchPriceOverride(models.Model):
    branch = models.ForeignKey(
        Branch,
        on_delete=models.CASCADE,
        related_name="price_overrides",
    )
    garment = models.ForeignKey(
        GarmentItem,
        on_delete=models.CASCADE,
        related_name="branch_prices",
    )

    washing_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    ironing_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    wash_iron_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    starching_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    starching_iron_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    starching_wash_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["garment__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "garment"],
                name="unique_branch_garment_price",
            )
        ]

    def __str__(self):
        return f"{self.branch.name} - {self.garment.name}"


class BranchGarment(models.Model):
    branch = models.ForeignKey(
        Branch,
        on_delete=models.CASCADE,
        related_name="custom_garments",
    )
    name = models.CharField(max_length=120)

    washing_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    ironing_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    wash_iron_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    starching_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    starching_iron_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    starching_wash_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "name"],
                name="unique_branch_custom_garment",
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.branch.name})"


class Order(models.Model):
    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        related_name="orders",
        null=True,
        blank=True,
    )

    class Service(models.TextChoices):
        WASHING = "WASHING", "Washing"
        IRONING = "IRONING", "Ironing"
        WASH_IRON = "WASH_IRON", "Washing + Ironing"
        STARCHING = "STARCHING", "Starching"
        STARCHING_IRON = "STARCHING_IRON", "Starching + Ironing"
        STARCHING_WASH = "STARCHING_WASH", "Starching + Washing"

    customer_name = models.CharField(max_length=150)
    customer_phone = models.CharField(max_length=30)
    items_brought = models.TextField(blank=True)

    service_needed = models.CharField(
        max_length=20,
        choices=Service.choices,
        default=Service.WASH_IRON,
    )

    is_urgent = models.BooleanField(default=False)
    express_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    fulfillment_type = models.CharField(
        max_length=30,
        choices=[
            ("SHOP", "Store Collection"),
            ("PICKUP", "Pickup"),
            ("DELIVERY", "Delivery"),
            ("PICKUP_DELIVERY", "Pickup & Delivery"),
        ],
        default="SHOP",
    )

    fulfillment_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    subtotal = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    discount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    amount_paid = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    collection_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    @property
    def balance(self):
        return max(
            Decimal("0.00"),
            self.total_amount - self.amount_paid
        )

    @property
    def payment_status(self):
        if self.balance <= Decimal("0.00"):
            return "Paid"
        if self.amount_paid > Decimal("0.00"):
            return "Part-paid"
        return "Unpaid"

    def save(self, *args, **kwargs):
        sub = max(
            Decimal("0.00"),
            self.subtotal or Decimal("0.00")
        )
        express = max(
            Decimal("0.00"),
            self.express_fee if self.is_urgent else Decimal("0.00"),
        )
        fulfillment = max(
            Decimal("0.00"),
            self.fulfillment_fee or Decimal("0.00"),
        )
        disc = max(
            Decimal("0.00"),
            self.discount or Decimal("0.00")
        )

        self.total_amount = max(
            Decimal("0.00"),
            sub + express + fulfillment - disc,
        )

        self.amount_paid = max(
            Decimal("0.00"),
            min(
                self.amount_paid or Decimal("0.00"),
                self.total_amount,
            ),
        )

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.customer_name} - #{self.pk}"


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="garments",
    )
    garment_name = models.CharField(max_length=150)
    service = models.CharField(max_length=30)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["id"]

    def save(self, *args, **kwargs):
        self.quantity = max(1, self.quantity)
        self.line_total = self.unit_price * self.quantity
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.garment_name} x {self.quantity}"


class Expense(models.Model):
    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        related_name="expenses",
        null=True,
        blank=True,
    )

    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    date = models.DateField()
    who_collected = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} - ₦{self.amount}"

    class Meta:
        ordering = ["-date", "-created_at"]


class CompanyAccessSettings(models.Model):
    password_hash = models.CharField(max_length=255)

    class Meta:
        verbose_name = "Company Access Settings"

    def __str__(self):
        return "Soft Laundry Access Settings"
