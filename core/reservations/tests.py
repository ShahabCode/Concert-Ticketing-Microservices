from datetime import timedelta
from concurrent import futures
from decimal import Decimal
from threading import Barrier, Thread
from unittest.mock import patch

import grpc

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from concerts.models import Concert, Salon, Seat
from reservations.models import ConcertSeat, Reservation
from reservations.payment_client import PaymentUnavailable, request_payment
from reservations.services import prepare_payment, reserve_seats
from rpc import payment_pb2, payment_pb2_grpc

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

    def hold_first_seat(self, minutes):
        reservation = Reservation.objects.create(
            user=self.concert.organizer,
            concert=self.concert,
            expires_at=timezone.now() + timedelta(minutes=minutes),
        )
        seat = self.concert.concert_seats.get(
            seat__section="floor", seat__row="B", seat__number=1
        )
        seat.status = ConcertSeat.Status.HELD
        seat.reservation = reservation
        seat.save()
        return seat

    def test_active_hold_is_shown_as_held(self):
        self.hold_first_seat(minutes=5)

        response = self.client.get(self.url)

        self.assertEqual(response.data[0]["status"], "held")

    def test_expired_hold_is_shown_as_available(self):
        seat = self.hold_first_seat(minutes=-1)

        response = self.client.get(self.url)

        self.assertEqual(response.data[0]["status"], "available")
        seat.refresh_from_db()
        self.assertEqual(seat.status, ConcertSeat.Status.HELD)  # GET never writes

    def test_seat_map_uses_fixed_number_of_queries(self):
        self.hold_first_seat(minutes=5)

        # 1 concert query + 1 seats query (with seat and reservation joined)
        with self.assertNumQueries(2):
            self.client.get(self.url)


class ReserveSeatsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="customer",
            email="customer@example.com",
            password="SecurePass123!",
        )
        cls.other_user = User.objects.create_user(
            username="other",
            email="other@example.com",
            password="SecurePass123!",
        )
        cls.salon = Salon.objects.create(
            name="Azadi Hall", city="Tehran", address="1 Main St"
        )
        cls.concert = cls.make_concert("Rock Night", days_from_now=30)
        cls.seat_1 = cls.make_concert_seat(cls.concert, number=1)
        cls.seat_2 = cls.make_concert_seat(cls.concert, number=2)

    @classmethod
    def make_concert(cls, title, days_from_now):
        starts_at = timezone.now() + timedelta(days=days_from_now)
        return Concert.objects.create(
            title=title,
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=3),
            salon=cls.salon,
            organizer=cls.user,
        )

    @classmethod
    def make_concert_seat(cls, concert, number):
        seat, _ = Seat.objects.get_or_create(
            salon=cls.salon, section="vip", row="A", number=number
        )
        return ConcertSeat.objects.create(
            concert=concert, seat=seat, price=Decimal("500000")
        )

    def expire(self, reservation):
        reservation.expires_at = timezone.now() - timedelta(minutes=1)
        reservation.save(update_fields=["expires_at"])

    def test_reserves_available_seats(self):
        reservation, unavailable = reserve_seats(
            self.user, self.concert, [self.seat_1.pk, self.seat_2.pk]
        )

        self.assertEqual(unavailable, [])
        self.assertEqual(reservation.status, Reservation.Status.PENDING)
        self.assertEqual(
            reservation.concert_seats.filter(status=ConcertSeat.Status.HELD).count(), 2
        )

    def test_reservation_expires_in_about_ten_minutes(self):
        before = timezone.now()

        reservation, _ = reserve_seats(self.user, self.concert, [self.seat_1.pk])

        self.assertGreaterEqual(reservation.expires_at, before + timedelta(minutes=10))
        self.assertLessEqual(
            reservation.expires_at, timezone.now() + timedelta(minutes=10)
        )

    def test_reports_unavailable_seats(self):
        reserve_seats(self.user, self.concert, [self.seat_1.pk])

        reservation, unavailable = reserve_seats(
            self.other_user, self.concert, [self.seat_1.pk, self.seat_2.pk]
        )

        self.assertEqual(unavailable, [self.seat_1.pk])
        self.assertEqual(list(reservation.concert_seats.all()), [self.seat_2])

    def test_fails_when_no_seat_is_available(self):
        reserve_seats(self.user, self.concert, [self.seat_1.pk])

        with self.assertRaises(ValidationError):
            reserve_seats(self.other_user, self.concert, [self.seat_1.pk])

        self.assertEqual(Reservation.objects.count(), 1)

    def test_seat_of_another_concert_is_not_reserved(self):
        other_concert = self.make_concert("Pop Night", days_from_now=40)
        other_seat = self.make_concert_seat(other_concert, number=1)

        _, unavailable = reserve_seats(
            self.user, self.concert, [self.seat_1.pk, other_seat.pk]
        )

        self.assertEqual(unavailable, [other_seat.pk])
        other_seat.refresh_from_db()
        self.assertEqual(other_seat.status, ConcertSeat.Status.AVAILABLE)

    def test_expired_seat_can_be_reserved_again(self):
        old, _ = reserve_seats(self.user, self.concert, [self.seat_1.pk])
        self.expire(old)

        new, unavailable = reserve_seats(
            self.other_user, self.concert, [self.seat_1.pk]
        )

        self.assertEqual(unavailable, [])
        old.refresh_from_db()
        self.assertEqual(old.status, Reservation.Status.EXPIRED)
        self.seat_1.refresh_from_db()
        self.assertEqual(self.seat_1.reservation, new)

    def test_started_concert_cannot_be_reserved(self):
        self.concert.starts_at = timezone.now() - timedelta(minutes=1)

        with self.assertRaises(ValidationError):
            reserve_seats(self.user, self.concert, [self.seat_1.pk])

        self.assertFalse(Reservation.objects.exists())


class ReservationApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            username="customer",
            email="customer@example.com",
            password="SecurePass123!",
        )
        cls.other_customer = User.objects.create_user(
            username="other",
            email="other@example.com",
            password="SecurePass123!",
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
            organizer=cls.customer,
        )
        cls.seat_1, cls.seat_2 = [
            ConcertSeat.objects.create(
                concert=cls.concert,
                seat=Seat.objects.create(
                    salon=salon, section="vip", row="A", number=number
                ),
                price=Decimal("500000"),
            )
            for number in (1, 2)
        ]

    def setUp(self):
        self.url = reverse("reservation-create", args=[self.concert.pk])

    def reserve(self, user, seat_ids):
        self.client.force_authenticate(user=user)
        return self.client.post(self.url, {"seat_ids": seat_ids}, format="json")

    def test_user_can_reserve_seats(self):
        response = self.reserve(self.customer, [self.seat_1.pk, self.seat_2.pk])

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["unavailable_seat_ids"], [])
        self.assertIn("expires_at", response.data)
        reservation = Reservation.objects.get(pk=response.data["reservation_id"])
        self.assertEqual(reservation.user, self.customer)
        self.assertEqual(reservation.concert_seats.count(), 2)

    def test_taken_seat_is_reported(self):
        self.reserve(self.customer, [self.seat_1.pk])

        response = self.reserve(
            self.other_customer, [self.seat_1.pk, self.seat_2.pk]
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["unavailable_seat_ids"], [self.seat_1.pk])

    def test_all_seats_taken_returns_400(self):
        self.reserve(self.customer, [self.seat_1.pk])

        response = self.reserve(self.other_customer, [self.seat_1.pk])

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_anonymous_user_cannot_reserve(self):
        response = self.client.post(
            self.url, {"seat_ids": [self.seat_1.pk]}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(Reservation.objects.exists())

    def test_invalid_seat_ids_are_rejected(self):
        for seat_ids in ([], [self.seat_1.pk, self.seat_1.pk], [0], "abc"):
            with self.subTest(seat_ids=seat_ids):
                response = self.reserve(self.customer, seat_ids)

                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        self.assertFalse(Reservation.objects.exists())

    def test_unknown_concert_returns_404(self):
        self.client.force_authenticate(user=self.customer)

        response = self.client.post(
            reverse("reservation-create", args=[999999]),
            {"seat_ids": [self.seat_1.pk]},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class ReservationConcurrencyTests(TransactionTestCase):
    """Real parallel transactions; needs PostgreSQL row locks."""

    USERS = 5

    def setUp(self):
        self.users = [
            User.objects.create_user(
                username=f"user{i}",
                email=f"user{i}@example.com",
                password="SecurePass123!",
            )
            for i in range(self.USERS)
        ]
        salon = Salon.objects.create(
            name="Azadi Hall", city="Tehran", address="1 Main St"
        )
        starts_at = timezone.now() + timedelta(days=30)
        self.concert = Concert.objects.create(
            title="Rock Night",
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=3),
            salon=salon,
            organizer=self.users[0],
        )
        self.seat = ConcertSeat.objects.create(
            concert=self.concert,
            seat=Seat.objects.create(salon=salon, section="vip", row="A", number=1),
            price=Decimal("500000"),
        )

    def test_only_one_user_gets_the_same_seat(self):
        barrier = Barrier(self.USERS)
        results = []

        def try_to_reserve(user):
            try:
                barrier.wait(timeout=10)  # all threads start together
                reserve_seats(user, self.concert, [self.seat.pk])
                results.append("reserved")
            except ValidationError:
                results.append("rejected")
            finally:
                connection.close()  # each thread has its own DB connection

        threads = [Thread(target=try_to_reserve, args=(u,)) for u in self.users]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        self.assertEqual(
            sorted(results), ["rejected"] * (self.USERS - 1) + ["reserved"]
        )
        self.assertEqual(Reservation.objects.count(), 1)


class PaymentSetupMixin:
    def setUp(self):
        self.user = User.objects.create_user(
            username="payer", email="payer@example.com", password="SecurePass123!"
        )
        salon = Salon.objects.create(name="Vahdat", city="Tehran", address="2 Main St")
        starts_at = timezone.now() + timedelta(days=30)
        concert = Concert.objects.create(
            title="Jazz Night",
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=2),
            salon=salon,
            organizer=self.user,
        )
        seats = [
            ConcertSeat.objects.create(
                concert=concert,
                seat=Seat.objects.create(
                    salon=salon, section="vip", row="A", number=number
                ),
                price=Decimal(price),
            )
            for number, price in ((1, "300.00"), (2, "500.00"))
        ]
        self.reservation, _ = reserve_seats(
            self.user, concert, [seat.pk for seat in seats]
        )

    def set_expiry(self, minutes):
        self.reservation.expires_at = timezone.now() + timedelta(minutes=minutes)
        self.reservation.save(update_fields=["expires_at"])


class PreparePaymentTests(PaymentSetupMixin, TestCase):
    def test_returns_total_price_of_the_seats(self):
        self.assertEqual(prepare_payment(self.reservation), Decimal("800.00"))

    def test_extends_a_hold_that_is_about_to_expire(self):
        self.set_expiry(minutes=1)

        prepare_payment(self.reservation)

        self.reservation.refresh_from_db()
        self.assertIsNotNone(self.reservation.payment_started_at)
        self.assertGreater(
            self.reservation.expires_at, timezone.now() + timedelta(minutes=4)
        )

    def test_never_shortens_the_hold(self):
        before = self.reservation.expires_at

        prepare_payment(self.reservation)

        self.reservation.refresh_from_db()
        self.assertEqual(self.reservation.expires_at, before)

    def test_hold_is_extended_only_once(self):
        self.set_expiry(minutes=1)
        prepare_payment(self.reservation)
        self.set_expiry(minutes=1)
        before = self.reservation.expires_at

        prepare_payment(self.reservation)

        self.reservation.refresh_from_db()
        self.assertEqual(self.reservation.expires_at, before)

    def test_expired_reservation_is_rejected(self):
        self.set_expiry(minutes=-1)

        with self.assertRaises(ValidationError):
            prepare_payment(self.reservation)

    def test_non_pending_reservation_is_rejected(self):
        self.reservation.status = Reservation.Status.PAID
        self.reservation.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            prepare_payment(self.reservation)


class ReservationPayApiTests(PaymentSetupMixin, APITestCase):
    def pay(self):
        url = reverse("reservation-pay", args=[self.reservation.pk])
        return self.client.post(url)

    @patch("reservations.views.request_payment")
    def test_owner_can_pay(self, request_payment_mock):
        request_payment_mock.return_value = payment_pb2.StartPaymentResponse(
            payment_request_id=1, transaction_id="abc", status="succeeded"
        )
        self.client.force_authenticate(self.user)

        response = self.pay()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "succeeded")
        request_payment_mock.assert_called_once_with(
            self.reservation.pk, self.user.pk, Decimal("800.00")
        )

    def test_other_user_gets_404(self):
        other = User.objects.create_user(
            username="stranger", email="s@example.com", password="SecurePass123!"
        )
        self.client.force_authenticate(other)

        self.assertEqual(self.pay().status_code, status.HTTP_404_NOT_FOUND)

    @patch("reservations.views.request_payment", side_effect=PaymentUnavailable)
    def test_payment_service_down_returns_503(self, _):
        self.client.force_authenticate(self.user)

        self.assertEqual(
            self.pay().status_code, status.HTTP_503_SERVICE_UNAVAILABLE
        )


class PaymentClientTests(SimpleTestCase):
    def test_sends_the_request_over_grpc(self):
        received = []

        class FakePayment(payment_pb2_grpc.PaymentServiceServicer):
            def StartPayment(self, request, context):
                received.append(request)
                return payment_pb2.StartPaymentResponse(status="succeeded")

        server = grpc.server(futures.ThreadPoolExecutor(max_workers=1))
        payment_pb2_grpc.add_PaymentServiceServicer_to_server(FakePayment(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        try:
            with override_settings(PAYMENT_GRPC_ADDRESS=f"127.0.0.1:{port}"):
                response = request_payment(5, 7, Decimal("800.00"))
        finally:
            server.stop(grace=None).wait()

        self.assertEqual(response.status, "succeeded")
        self.assertEqual(received[0].amount, "800.00")

