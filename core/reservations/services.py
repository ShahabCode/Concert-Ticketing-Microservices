import logging
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from concerts.models import Concert, Seat
from reservations.models import ConcertSeat, Reservation, Ticket

logger = logging.getLogger(__name__)

PAYMENT_GRACE_PERIOD = timedelta(minutes=5)


@transaction.atomic
def generate_concert_seats(concert, prices):
    concert = Concert.objects.select_for_update().get(pk=concert.pk)

    if ConcertSeat.objects.filter(concert=concert).exists():
        raise ValidationError(
            "Concert seats have already been generated."
        )

    seats = Seat.objects.filter(salon=concert.salon)

    if not seats.exists():
        raise ValidationError(
            "Cannot generate concert seats: the salon has no seats."
        )

    sections = set(seats.values_list("section", flat=True))
    missing_sections = sections - prices.keys()

    if missing_sections:
        raise ValidationError(
            f"Missing prices for sections: {', '.join(sorted(missing_sections))}"
        )

    concert_seats = [
        ConcertSeat(
            concert=concert,
            seat=seat,
            price=prices[seat.section],
        )
        for seat in seats
    ]

    return ConcertSeat.objects.bulk_create(concert_seats)


@transaction.atomic
def release_expired_reservations(concert):
    expired_reservations = list(
        Reservation.objects
        .select_for_update()
        .filter(
            concert=concert,
            status=Reservation.Status.PENDING,
            expires_at__lte=timezone.now(),
        )
        .order_by("id")
    )

    reservation_ids = [reservation.id for reservation in expired_reservations]

    if not reservation_ids:
        return

    ConcertSeat.objects.filter(
        concert=concert,
        reservation_id__in=reservation_ids,
        status=ConcertSeat.Status.HELD,
    ).update(
        status=ConcertSeat.Status.AVAILABLE,
        reservation=None,
    )

    Reservation.objects.filter(
        id__in=reservation_ids,
    ).update(
        status=Reservation.Status.EXPIRED,
    )


@transaction.atomic
def reserve_seats(user, concert, seat_ids):
    if concert.starts_at <= timezone.now():
        raise ValidationError(
            "Cannot reserve seats for a concert that has already started."
        )

    requested_ids = set(seat_ids)

    release_expired_reservations(concert)

    available_seats = list(
        ConcertSeat.objects
        .select_for_update()
        .filter(
            concert=concert,
            id__in=requested_ids,
            status=ConcertSeat.Status.AVAILABLE,
        )
        .order_by("id")
    )

    available_ids = {seat.id for seat in available_seats}

    unavailable_ids = sorted(requested_ids - available_ids)

    if not available_seats:
        raise ValidationError("None of the requested seats are available.")

    reservation = Reservation.objects.create(
        user=user,
        concert=concert,
        status=Reservation.Status.PENDING,
        expires_at=timezone.now() + timedelta(minutes=10),
    )

    ConcertSeat.objects.filter(
        id__in=available_ids,
        concert=concert,
    ).update(
        status=ConcertSeat.Status.HELD,
        reservation=reservation,
    )

    return reservation, unavailable_ids


@transaction.atomic
def prepare_payment(reservation):
    """Check the reservation, extend its hold once and return the amount to pay."""
    # Lock the row and re-read it: the object passed in may already be stale.
    reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
    now = timezone.now()

    if reservation.status != Reservation.Status.PENDING or reservation.expires_at <= now:
        raise ValidationError("This reservation cannot be paid.")

    # Extend the hold only once, and never shorten it.
    if reservation.payment_started_at is None:
        reservation.payment_started_at = now
        reservation.expires_at = max(
            reservation.expires_at, now + PAYMENT_GRACE_PERIOD
        )
        reservation.save(update_fields=["payment_started_at", "expires_at"])

    # The database adds up the prices; the client never sends the amount.
    return reservation.concert_seats.aggregate(total=Sum("price"))["total"]


@transaction.atomic
def finalize_payment(reservation_id):
    """Apply a successful payment. Safe to call any number of times.

    Returns the reservation: PAID means the tickets exist; any other status means
    the seats are gone and a refund has been recorded.
    """
    # Lock order: Reservation first, then ConcertSeat, the same order as
    # release_expired_reservations. So the two can never run into each other.
    reservation = Reservation.objects.select_for_update().get(pk=reservation_id)

    if reservation.status == Reservation.Status.PAID:
        return reservation

    if reservation.status != Reservation.Status.PENDING:
        # No exception here: a rollback would also erase this record.
        if reservation.refund_required_at is None:
            reservation.refund_required_at = timezone.now()
            reservation.save(update_fields=["refund_required_at"])
            logger.warning("Refund required for reservation %s", reservation.pk)
        return reservation

    # expires_at is deliberately not checked: while the reservation is still
    # pending, its seats have not been given to anyone else.
    seats = list(
        ConcertSeat.objects
        .select_for_update()
        .filter(reservation=reservation)
        .order_by("id")
    )
    if not seats:
        raise RuntimeError(f"Pending reservation {reservation.pk} has no seats.")

    Ticket.objects.bulk_create(
        [
            Ticket(concert_seat=seat, reservation=reservation, price=seat.price)
            for seat in seats
        ]
    )
    ConcertSeat.objects.filter(pk__in=[seat.pk for seat in seats]).update(
        status=ConcertSeat.Status.SOLD
    )
    reservation.status = Reservation.Status.PAID
    reservation.save(update_fields=["status"])

    return reservation
