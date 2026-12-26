from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from concerts.models import Concert, Seat
from reservations.models import ConcertSeat, Reservation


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