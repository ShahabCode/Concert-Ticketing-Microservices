from django.core.exceptions import ValidationError
from django.db import transaction

from concerts.models import Concert, Seat
from reservations.models import ConcertSeat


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