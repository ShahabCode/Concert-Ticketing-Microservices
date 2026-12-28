import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class Reservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reservations"
    )
    concert = models.ForeignKey(
        "concerts.Concert", on_delete=models.PROTECT, related_name="reservations"
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    payment_started_at = models.DateTimeField(null=True, blank=True)
    # Set when money was taken but the seats could no longer be sold.
    refund_required_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            # Used by the periodic cleanup of expired reservations.
            models.Index(fields=["status", "expires_at"], name="reservation_status_exp_idx"),
        ]

    def __str__(self):
        return f"Reservation #{self.pk} ({self.status})"


class ConcertSeat(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        HELD = "held", "Held"
        SOLD = "sold", "Sold"

    concert = models.ForeignKey(
        "concerts.Concert", on_delete=models.PROTECT, related_name="concert_seats"
    )
    seat = models.ForeignKey(
        "concerts.Seat", on_delete=models.PROTECT, related_name="concert_seats"
    )
    price = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.AVAILABLE
    )
    reservation = models.ForeignKey(
        Reservation,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="concert_seats",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["concert", "seat"], name="unique_seat_per_concert"
            ),
            models.CheckConstraint(
                condition=Q(price__gt=0), name="concert_seat_price_positive"
            ),
            # available <=> no reservation; held/sold <=> has a reservation.
            # (String literals: the Status class is not reachable inside Meta.)
            models.CheckConstraint(
                condition=(
                    Q(status="available", reservation__isnull=True)
                    | Q(status__in=["held", "sold"], reservation__isnull=False)
                ),
                name="concert_seat_status_matches_reservation",
            ),
        ]

    def __str__(self):
        return f"{self.concert} - {self.seat} ({self.status})"


class Ticket(models.Model):
    class Status(models.TextChoices):
        VALID = "valid", "Valid"
        USED = "used", "Used"
        CANCELLED = "cancelled", "Cancelled"

    # OneToOneField = ForeignKey + unique: one ticket per concert seat.
    concert_seat = models.OneToOneField(
        ConcertSeat, on_delete=models.PROTECT, related_name="ticket"
    )
    reservation = models.ForeignKey(
        Reservation, on_delete=models.PROTECT, related_name="tickets"
    )
    # Embedded in the QR code, so it must be unguessable.
    ticket_code = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.VALID
    )
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(price__gt=0), name="ticket_price_positive"),
        ]

    def __str__(self):
        return f"Ticket {self.ticket_code}"