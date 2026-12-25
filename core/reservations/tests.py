from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from concerts.models import Concert, Salon, Seat
from reservations.models import ConcertSeat

User = get_user_model()


class GenerateConcertSeatsTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organizer = User.objects.create_user(
            username="organizer",
            email="organizer@example.com",
            password="SecurePass123!",
            role=User.Role.ORGANIZER,
        )

        cls.customer = User.objects.create_user(
            username="customer",
            email="customer@example.com",
            password="SecurePass123!",
        )

        cls.other_organizer = User.objects.create_user(
            username="other_organizer",
            email="other@example.com",
            password="SecurePass123!",
            role=User.Role.ORGANIZER,
        )

        cls.salon = Salon.objects.create(
            name="Azadi Hall",
            city="Tehran",
            address="1 Main St",
        )

        starts_at = timezone.now() + timedelta(days=30)

        cls.concert = Concert.objects.create(
            title="Rock Night",
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=3),
            salon=cls.salon,
            organizer=cls.organizer,
        )

    def setUp(self):
        self.url = reverse(
            "concert-seats",
            args=[self.concert.pk],
        )

        self.create_seats()

        self.payload = {
            "prices": {
                "vip": "900000",
                "floor": "600000",
            }
        }

    def create_seats(self):
        Seat.objects.create(
            salon=self.salon,
            section=Seat.Section.VIP,
            row="A",
            number=1,
        )
        Seat.objects.create(
            salon=self.salon,
            section=Seat.Section.VIP,
            row="A",
            number=2,
        )
        Seat.objects.create(
            salon=self.salon,
            section=Seat.Section.FLOOR,
            row="B",
            number=1,
        )

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def test_organizer_can_generate_concert_seats(self):
        self.authenticate(self.organizer)

        response = self.client.post(
            self.url,
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["created_count"], 3)
        self.assertEqual(
            ConcertSeat.objects.filter(concert=self.concert).count(),
            3,
        )

    def test_generated_seats_have_correct_prices(self):
        self.authenticate(self.organizer)

        self.client.post(self.url, self.payload, format="json")

        vip_seats = ConcertSeat.objects.filter(
            concert=self.concert,
            seat__section=Seat.Section.VIP,
        )

        floor_seats = ConcertSeat.objects.filter(
            concert=self.concert,
            seat__section=Seat.Section.FLOOR,
        )

        self.assertEqual(vip_seats.count(), 2)
        self.assertEqual(floor_seats.count(), 1)

        self.assertTrue(
            all(seat.price == Decimal("900000") for seat in vip_seats)
        )
        self.assertTrue(
            all(seat.price == Decimal("600000") for seat in floor_seats)
        )

    def test_generated_seats_have_available_status_and_no_reservation(self):
        self.authenticate(self.organizer)

        self.client.post(self.url, self.payload, format="json")

        concert_seats = ConcertSeat.objects.filter(concert=self.concert)

        self.assertEqual(concert_seats.count(), 3)

        for concert_seat in concert_seats:
            self.assertEqual(
                concert_seat.status,
                ConcertSeat.Status.AVAILABLE,
            )
            self.assertIsNone(concert_seat.reservation_id)

    def test_anonymous_user_cannot_generate_seats(self):
        response = self.client.post(
            self.url,
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_customer_cannot_generate_seats(self):
        self.authenticate(self.customer)

        response = self.client.post(
            self.url,
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_another_organizer_cannot_generate_seats(self):
        self.authenticate(self.other_organizer)

        response = self.client.post(
            self.url,
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unknown_concert_returns_404(self):
        self.authenticate(self.organizer)

        url = reverse(
            "concert-seats",
            args=[999999],
        )

        response = self.client.post(
            url,
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_zero_price_is_rejected(self):
        self.authenticate(self.organizer)

        payload = {
            "prices": {
                "vip": "0",
                "floor": "600000",
            }
        }

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ConcertSeat.objects.exists())

    def test_negative_price_is_rejected(self):
        self.authenticate(self.organizer)

        payload = {
            "prices": {
                "vip": "-100",
                "floor": "600000",
            }
        }

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ConcertSeat.objects.exists())

    def test_invalid_decimal_price_is_rejected(self):
        self.authenticate(self.organizer)

        payload = {
            "prices": {
                "vip": "900000.123",
                "floor": "600000",
            }
        }

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ConcertSeat.objects.exists())

    def test_empty_prices_are_rejected(self):
        self.authenticate(self.organizer)

        response = self.client.post(
            self.url,
            {"prices": {}},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_prices_field_is_rejected(self):
        self.authenticate(self.organizer)

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_section_price_is_rejected(self):
        self.authenticate(self.organizer)

        payload = {
            "prices": {
                "vip": "900000",
            }
        }

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            ConcertSeat.objects.filter(concert=self.concert).count(),
            0,
        )

    def test_seats_cannot_be_generated_twice(self):
        self.authenticate(self.organizer)

        first_response = self.client.post(
            self.url,
            self.payload,
            format="json",
        )

        second_response = self.client.post(
            self.url,
            self.payload,
            format="json",
        )

        self.assertEqual(
            first_response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            second_response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            ConcertSeat.objects.filter(concert=self.concert).count(),
            3,
        )

    def test_salon_without_seats_is_rejected(self):
        self.authenticate(self.organizer)

        empty_salon = Salon.objects.create(
            name="Empty Hall",
            city="Tehran",
            address="2 Main St",
        )

        starts_at = timezone.now() + timedelta(days=40)

        empty_concert = Concert.objects.create(
            title="Empty Concert",
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=3),
            salon=empty_salon,
            organizer=self.organizer,
        )

        url = reverse(
            "concert-seats",
            args=[empty_concert.pk],
        )

        response = self.client.post(
            url,
            self.payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(
            ConcertSeat.objects.filter(concert=empty_concert).exists()
        )

    def test_database_rejects_non_positive_price(self):
        seat = Seat.objects.first()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConcertSeat.objects.create(
                    concert=self.concert,
                    seat=seat,
                    price=Decimal("0"),
                )

    def test_database_rejects_held_seat_without_reservation(self):
        seat = Seat.objects.first()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConcertSeat.objects.create(
                    concert=self.concert,
                    seat=seat,
                    price=Decimal("100"),
                    status=ConcertSeat.Status.HELD,
                    reservation=None,
                )


class ConcertSeatMapTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        organizer = User.objects.create_user(
            username="organizer",
            email="organizer@example.com",
            password="SecurePass123!",
            role=User.Role.ORGANIZER,
        )
        salon = Salon.objects.create(
            name="Azadi Hall", city="Tehran", address="1 Main St"
        )
        starts_at = timezone.now() + timedelta(days=30)
        cls.concert = Concert.objects.create(
            title="Rock Night",
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=3),
            salon=salon,
            organizer=organizer,
        )

        for section, row, number in [("vip", "A", 2), ("floor", "B", 1), ("vip", "A", 1)]:
            seat = Seat.objects.create(
                salon=salon, section=section, row=row, number=number
            )
            ConcertSeat.objects.create(
                concert=cls.concert, seat=seat, price=Decimal("500000")
            )

    def setUp(self):
        self.url = reverse("concert-seats", args=[self.concert.pk])

    def test_seat_map_is_public_and_ordered(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [(s["section"], s["row"], s["number"]) for s in response.data],
            [("floor", "B", 1), ("vip", "A", 1), ("vip", "A", 2)],
        )

    def test_seat_map_exposes_only_public_fields(self):
        response = self.client.get(self.url)

        self.assertEqual(
            set(response.data[0]),
            {"id", "section", "row", "number", "price", "status"},
        )

    def test_unknown_concert_returns_404(self):
        response = self.client.get(reverse("concert-seats", args=[999999]))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_seat_map_uses_fixed_number_of_queries(self):
        # 1 concert query + 1 seats query (with seat joined)
        with self.assertNumQueries(2):
            self.client.get(self.url)