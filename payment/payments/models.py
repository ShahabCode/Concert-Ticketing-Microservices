import uuid

from django.db import models
from django.db.models import Q


class PaymentRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    # One payment request per reservation; retries are new transactions.
    reservation_id = models.PositiveBigIntegerField(unique=True)
    user_id = models.PositiveBigIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="payment_request_amount_positive"
            ),
        ]

    def __str__(self):
        return f"PaymentRequest #{self.pk} - {self.status}"


class Transaction(models.Model):
    class Status(models.TextChoices):
        # PENDING also covers "no answer yet": the money may have been taken.
        PENDING = "pending", "Pending"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    payment_request = models.ForeignKey(
        PaymentRequest, on_delete=models.PROTECT, related_name="transactions"
    )
    transaction_id = models.UUIDField(
        default=uuid.uuid4, unique=True, editable=False
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Transaction {self.transaction_id} - {self.status}"
