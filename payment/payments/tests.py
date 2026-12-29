import json
import threading
from decimal import Decimal
from unittest.mock import Mock, patch

import grpc
import pika

from django.conf import settings
from django.db import IntegrityError, connection
from django.test import (
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    override_settings,
)

from payments import events
from payments.bank import charge
from payments.grpc_server import create_server
from payments.grpc_servicer import PaymentServicer
from payments.models import PaymentRequest, Transaction
from payments.services import process_payment, start_payment
from rpc import payment_pb2, payment_pb2_grpc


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


def start(reservation_id=42):
    return start_payment(
        reservation_id=reservation_id, user_id=7, amount=Decimal("800.00")
    )


class StartPaymentTests(TestCase):
    def test_first_call_creates_pending_records(self):
        payment_request, transaction, created = start()

        self.assertTrue(created)

        self.assertEqual(payment_request.reservation_id, 42)
        self.assertEqual(payment_request.user_id, 7)
        self.assertEqual(payment_request.amount, Decimal("800.00"))
        self.assertEqual(transaction.payment_request, payment_request)
        self.assertEqual(transaction.status, Transaction.Status.PENDING)

    def test_repeated_call_returns_pending_transaction(self):
        _, first, _ = start()
        _, second, created = start()

        self.assertFalse(created)
        self.assertEqual(second.pk, first.pk)
        self.assertEqual(PaymentRequest.objects.count(), 1)
        self.assertEqual(Transaction.objects.count(), 1)

    def test_succeeded_payment_is_not_charged_again(self):
        _, first, _ = start()
        first.status = Transaction.Status.SUCCEEDED
        first.save()

        _, second, _ = start()

        self.assertEqual(second.pk, first.pk)
        self.assertEqual(Transaction.objects.count(), 1)

    def test_retry_after_failure_creates_new_transaction(self):
        payment_request, first, _ = start()
        first.status = Transaction.Status.FAILED
        first.save()
        payment_request.status = PaymentRequest.Status.FAILED
        payment_request.save()

        payment_request, second, _ = start()

        self.assertNotEqual(second.pk, first.pk)
        self.assertEqual(second.status, Transaction.Status.PENDING)
        self.assertEqual(payment_request.status, PaymentRequest.Status.PENDING)
        self.assertEqual(PaymentRequest.objects.count(), 1)


class StartPaymentConcurrencyTests(TransactionTestCase):
    def run_together(self, reservation_id, workers=5):
        barrier = threading.Barrier(workers)
        errors = []

        def work():
            try:
                barrier.wait()
                start(reservation_id)
            except Exception as error:
                errors.append(error)
            finally:
                connection.close()

        threads = [threading.Thread(target=work) for _ in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertEqual(
            Transaction.objects.filter(
                payment_request__reservation_id=reservation_id,
                status=Transaction.Status.PENDING,
            ).count(),
            1,
        )

    def test_simultaneous_first_calls(self):
        for reservation_id in range(1, 11):
            self.run_together(reservation_id)

    def test_simultaneous_retries_after_failure(self):
        for reservation_id in range(1, 11):
            payment_request = PaymentRequest.objects.create(
                reservation_id=reservation_id, user_id=7, amount=Decimal("800.00")
            )
            Transaction.objects.create(
                payment_request=payment_request, status=Transaction.Status.FAILED
            )
            self.run_together(reservation_id)


class MockBankTests(SimpleTestCase):
    def test_normal_amount_succeeds(self):
        self.assertEqual(charge(Decimal("800.00")), Transaction.Status.SUCCEEDED)

    def test_amount_ending_in_01_fails(self):
        self.assertEqual(charge(Decimal("800.01")), Transaction.Status.FAILED)

    def test_amount_ending_in_02_stays_pending(self):
        self.assertEqual(charge(Decimal("800.02")), Transaction.Status.PENDING)


class ProcessPaymentTests(TestCase):
    def process(self, amount="800.00"):
        return process_payment(
            reservation_id=42, user_id=7, amount=Decimal(amount)
        )

    def assert_saved_status(self, amount, expected):
        payment_request, transaction = self.process(amount)
        payment_request.refresh_from_db()
        transaction.refresh_from_db()

        self.assertEqual(transaction.status, expected)
        self.assertEqual(payment_request.status, expected)

    def test_successful_payment_is_saved(self):
        self.assert_saved_status("800.00", Transaction.Status.SUCCEEDED)

    def test_declined_payment_is_saved(self):
        self.assert_saved_status("800.01", Transaction.Status.FAILED)

    def test_unanswered_payment_stays_pending(self):
        self.assert_saved_status("800.02", Transaction.Status.PENDING)

    def test_bank_is_charged_only_once(self):
        with patch("payments.services.charge", wraps=charge) as bank:
            self.process()
            self.process()

        self.assertEqual(bank.call_count, 1)

    def test_bank_is_not_called_again_while_pending(self):
        with patch("payments.services.charge", wraps=charge) as bank:
            self.process("800.02")
            self.process("800.02")

        self.assertEqual(bank.call_count, 1)


def payment_message(amount="800.00"):
    return payment_pb2.StartPaymentRequest(
        reservation_id=42, user_id=7, amount=amount
    )


class PaymentServicerTests(TestCase):
    def call(self, amount="800.00"):
        return PaymentServicer().StartPayment(payment_message(amount), Mock())

    def test_response_describes_the_saved_payment(self):
        response = self.call()
        transaction = Transaction.objects.get()

        self.assertEqual(response.payment_request_id, transaction.payment_request_id)
        self.assertEqual(response.transaction_id, str(transaction.transaction_id))
        self.assertEqual(response.status, "succeeded")
        self.assertEqual(transaction.payment_request.amount, Decimal("800.00"))

    def test_declined_payment(self):
        self.assertEqual(self.call("800.01").status, "failed")

    def test_repeated_call_returns_the_same_transaction(self):
        self.assertEqual(self.call().transaction_id, self.call().transaction_id)


class GetPaymentStatusTests(TestCase):
    def status(self, reservation_id):
        request = payment_pb2.GetPaymentStatusRequest(reservation_id=reservation_id)
        return PaymentServicer().GetPaymentStatus(request, Mock())

    def test_returns_the_saved_transaction_without_charging(self):
        started = PaymentServicer().StartPayment(payment_message(), Mock())
        reservation_id = PaymentRequest.objects.get().reservation_id

        with patch("payments.services.charge") as charge_mock:
            response = self.status(reservation_id)

        charge_mock.assert_not_called()
        self.assertEqual(response.transaction_id, started.transaction_id)
        self.assertEqual(response.status, "succeeded")
        self.assertEqual(Transaction.objects.count(), 1)

    def test_latest_attempt_is_returned_when_none_succeeded(self):
        PaymentServicer().StartPayment(payment_message("800.01"), Mock())
        latest = PaymentServicer().StartPayment(payment_message("800.01"), Mock())
        reservation_id = PaymentRequest.objects.get().reservation_id

        self.assertEqual(
            self.status(reservation_id).transaction_id, latest.transaction_id
        )

    def test_unknown_reservation_is_not_found(self):
        server, port = create_server("127.0.0.1:0")
        server.start()
        try:
            with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
                stub = payment_pb2_grpc.PaymentServiceStub(channel)
                with self.assertRaises(grpc.RpcError) as caught:
                    stub.GetPaymentStatus(
                        payment_pb2.GetPaymentStatusRequest(reservation_id=999),
                        timeout=5,
                    )
        finally:
            server.stop(grace=None).wait()

        self.assertEqual(caught.exception.code(), grpc.StatusCode.NOT_FOUND)


class GrpcNetworkTests(TransactionTestCase):
    def test_call_through_a_real_server(self):
        server, port = create_server("127.0.0.1:0")
        server.start()
        try:
            with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
                stub = payment_pb2_grpc.PaymentServiceStub(channel)
                response = stub.StartPayment(payment_message(), timeout=5)
        finally:
            server.stop(grace=None).wait()

        self.assertEqual(response.status, "succeeded")


class PublishTests(TestCase):
    """Real RabbitMQ, with its own exchange and queue."""

    EXCHANGE = "test.payment.events.publisher"
    QUEUE = "test.payment.published"

    def setUp(self):
        name = patch.object(events, "EXCHANGE", self.EXCHANGE)
        name.start()
        self.addCleanup(name.stop)
        self.connection = pika.BlockingConnection(
            pika.URLParameters(settings.RABBITMQ_URL)
        )
        self.channel = self.connection.channel()
        self.channel.exchange_declare(
            self.EXCHANGE, exchange_type="topic", durable=True
        )
        self.addCleanup(self.clean_up)

    def clean_up(self):
        self.channel.queue_delete(self.QUEUE)
        self.channel.exchange_delete(self.EXCHANGE)
        self.connection.close()

    def bind_queue(self):
        self.channel.queue_declare(self.QUEUE, durable=True)
        self.channel.queue_bind(self.QUEUE, self.EXCHANGE, events.SUCCEEDED_KEY)

    def pay(self, amount="800.00"):
        return process_payment(reservation_id=15, user_id=1, amount=Decimal(amount))

    def next_message(self):
        return self.channel.basic_get(self.QUEUE, auto_ack=True)

    def test_success_is_published_once(self):
        self.bind_queue()

        _, payment_transaction = self.pay()
        self.pay()  # repeated request

        _, properties, body = self.next_message()
        data = json.loads(body)
        self.assertEqual(data["reservation_id"], 15)
        self.assertEqual(
            data["transaction_id"], str(payment_transaction.transaction_id)
        )
        self.assertEqual(properties.delivery_mode, 2)  # persistent
        self.assertIsNone(self.next_message()[0])

    def test_unsuccessful_payment_publishes_nothing(self):
        self.bind_queue()

        self.pay("800.01")
        self.pay("800.02")

        self.assertIsNone(self.next_message()[0])

    def test_message_that_reaches_no_queue_is_reported(self):
        with self.assertLogs(events.logger, "ERROR"):
            _, payment_transaction = self.pay()

        self.assertEqual(payment_transaction.status, "succeeded")

    @override_settings(RABBITMQ_URL="amqp://guest:guest@127.0.0.1:1/")
    def test_broker_down_does_not_fail_the_payment(self):
        with self.assertLogs(events.logger, "ERROR"):
            _, payment_transaction = self.pay()

        self.assertEqual(payment_transaction.status, "succeeded")
