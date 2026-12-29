import json
import time
from decimal import Decimal
from unittest.mock import patch

import pika
from django.conf import settings
from django.db import OperationalError
from django.test import TransactionTestCase

from reservations import events
from reservations.models import Reservation, Ticket
from reservations.tests import PaymentSetupMixin, release_and_expire

TEST_NAMES = {
    "EXCHANGE": "test.payment.events",
    "QUEUE": "test.core.payment-results",
    "RETRY_QUEUE": "test.core.payment-results.retry",
    "DEAD_QUEUE": "test.core.payment-results.dlq",
    "RETRY_DELAY_MS": 100,
    "MAX_ATTEMPTS": 3,
}


class PaymentEventConsumerTests(PaymentSetupMixin, TransactionTestCase):
    """Real RabbitMQ and real database; its own queues, so nothing else is touched."""

    def setUp(self):
        super().setUp()
        names = patch.multiple(events, **TEST_NAMES)
        names.start()
        self.addCleanup(names.stop)
        self.connection, self.channel = events.open_channel(settings.RABBITMQ_URL)
        self.addCleanup(self.delete_topology)
        for queue in (events.QUEUE, events.RETRY_QUEUE, events.DEAD_QUEUE):
            self.channel.queue_purge(queue)

    def delete_topology(self):
        for queue in (events.QUEUE, events.RETRY_QUEUE, events.DEAD_QUEUE):
            self.channel.queue_delete(queue)
        self.channel.exchange_delete(events.EXCHANGE)
        self.connection.close()

    def publish(self, body):
        self.channel.basic_publish(
            events.EXCHANGE, events.SUCCEEDED_KEY, body, mandatory=True
        )

    def publish_success(self, reservation_id=None):
        self.publish(
            json.dumps({"reservation_id": reservation_id or self.reservation.pk})
        )

    def get(self, queue):
        for _ in range(300):
            method, properties, body = self.channel.basic_get(queue)
            if method:
                return method, properties, body
            time.sleep(0.01)
        self.fail(f"No message arrived in {queue}")

    def consume_one(self):
        events.on_message(self.channel, *self.get(events.QUEUE))

    def assert_empty(self, *queues):
        for queue in queues:
            state = self.channel.queue_declare(queue, passive=True)
            self.assertEqual(state.method.message_count, 0, queue)

    def test_success_event_issues_the_tickets(self):
        self.publish_success()

        self.consume_one()

        self.reservation.refresh_from_db()
        self.assertEqual(self.reservation.status, Reservation.Status.PAID)
        self.assertEqual(Ticket.objects.count(), 2)
        self.assert_empty(events.QUEUE, events.RETRY_QUEUE, events.DEAD_QUEUE)

    def test_duplicate_event_issues_nothing_new(self):
        self.publish_success()
        self.publish_success()

        self.consume_one()
        self.consume_one()

        self.assertEqual(Ticket.objects.count(), 2)
        self.assert_empty(events.QUEUE, events.DEAD_QUEUE)

    def test_released_reservation_records_a_refund(self):
        release_and_expire(self)
        self.publish_success()

        self.consume_one()

        self.reservation.refresh_from_db()
        self.assertIsNotNone(self.reservation.refund_required_at)
        self.assert_empty(events.QUEUE, events.DEAD_QUEUE)

    def test_bad_messages_go_to_the_dead_letter_queue(self):
        for body in ("not json", "[]", '{"reservation_id": true}',
                     '{"reservation_id": 999999}'):
            with self.subTest(body=body), self.assertLogs(events.logger, "ERROR"):
                self.publish(body)

                self.consume_one()

                method, _, dead = self.get(events.DEAD_QUEUE)
                self.channel.basic_ack(method.delivery_tag)
                self.assertEqual(dead.decode(), body)

    def test_temporary_failure_is_retried_after_a_delay(self):
        self.publish_success()

        with patch.object(
            events, "finalize_payment", side_effect=OperationalError
        ), self.assertLogs(events.logger, "ERROR"):
            self.consume_one()
        self.consume_one()  # comes back from the retry queue

        self.assertEqual(Ticket.objects.count(), 2)

    def test_gives_up_after_the_last_attempt(self):
        self.publish_success()

        with patch.object(
            events, "finalize_payment", side_effect=OperationalError
        ), self.assertLogs(events.logger, "ERROR"):
            for _ in range(events.MAX_ATTEMPTS):
                self.consume_one()

        _, properties, _ = self.get(events.DEAD_QUEUE)
        self.assertEqual(properties.headers["attempts"], events.MAX_ATTEMPTS)
        self.assert_empty(events.QUEUE, events.RETRY_QUEUE)

    def test_message_is_redelivered_if_the_consumer_dies_before_ack(self):
        self.publish_success()

        with patch.object(self.channel, "basic_ack", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.consume_one()
        self.connection.close()  # the dead consumer's connection
        self.connection, self.channel = events.open_channel(settings.RABBITMQ_URL)
        method, properties, body = self.get(events.QUEUE)

        self.assertTrue(method.redelivered)
        events.on_message(self.channel, method, properties, body)
        self.assertEqual(Ticket.objects.count(), 2)
