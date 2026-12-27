from decimal import Decimal

from django.db import IntegrityError
from django.test import TestCase

from payments.models import PaymentRequest, Transaction


class PaymentModelTests(TestCase):
    def create_request(self, reservation_id=1, amount="800.00"):
        return PaymentRequest.objects.create(
            reservation_id=reservation_id, user_id=1, amount=Decimal(amount)
        )

    def test_new_records_are_pending(self):
        payment_request = self.create_request()
        transaction = Transaction.objects.create(payment_request=payment_request)

        self.assertEqual(payment_request.status, PaymentRequest.Status.PENDING)
        self.assertEqual(transaction.status, Transaction.Status.PENDING)

    def test_one_payment_request_per_reservation(self):
        self.create_request()

        with self.assertRaises(IntegrityError):
            self.create_request()

    def test_amount_must_be_positive(self):
        with self.assertRaises(IntegrityError):
            self.create_request(amount="0.00")
