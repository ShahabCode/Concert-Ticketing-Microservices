"""Consumes Payment's events from RabbitMQ.

A message is removed from the main queue only after it has been handled, or
after it has been safely copied to the retry queue or the dead-letter queue.
"""

import json
import logging

import pika
from django.db import close_old_connections

from reservations.models import Reservation
from reservations.services import finalize_payment

logger = logging.getLogger(__name__)

EXCHANGE = "payment.events"
SUCCEEDED_KEY = "payment.succeeded"
QUEUE = "core.payment-results"
RETRY_QUEUE = "core.payment-results.retry"
DEAD_QUEUE = "core.payment-results.dlq"
RETRY_DELAY_MS = 10_000
MAX_ATTEMPTS = 10


def declare_topology(channel):
    """Create what is missing; declaring something that exists does nothing."""
    channel.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
    channel.queue_declare(QUEUE, durable=True)
    channel.queue_bind(QUEUE, EXCHANGE, routing_key=SUCCEEDED_KEY)
    # Nobody consumes the retry queue: when a message's time runs out,
    # RabbitMQ moves it back to the main queue.
    channel.queue_declare(
        RETRY_QUEUE,
        durable=True,
        arguments={
            "x-message-ttl": RETRY_DELAY_MS,
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": QUEUE,
        },
    )
    channel.queue_declare(DEAD_QUEUE, durable=True)


def _move(channel, queue, body, attempts):
    channel.basic_publish(
        exchange="",
        routing_key=queue,
        body=body,
        properties=pika.BasicProperties(
            delivery_mode=pika.DeliveryMode.Persistent,
            headers={"attempts": attempts},
        ),
        mandatory=True,
    )


def _read_reservation_id(body):
    try:
        value = json.loads(body)["reservation_id"]
    except (ValueError, KeyError, TypeError):
        return None
    # type() and not isinstance(): True is an int, but not an id.
    return value if type(value) is int and value > 0 else None


def on_message(channel, method, properties, body):
    attempts = (properties.headers or {}).get("attempts", 0) + 1
    reservation_id = _read_reservation_id(body)

    if reservation_id is None:
        logger.error("Unreadable message moved to %s: %r", DEAD_QUEUE, body)
        _move(channel, DEAD_QUEUE, body, attempts)
    else:
        close_old_connections()
        try:
            finalize_payment(reservation_id)
        except Reservation.DoesNotExist:
            logger.error("Unknown reservation %s", reservation_id)
            _move(channel, DEAD_QUEUE, body, attempts)
        except Exception:
            # Usually temporary (database down): try again later, a few times.
            logger.exception(
                "Attempt %s failed for reservation %s", attempts, reservation_id
            )
            queue = RETRY_QUEUE if attempts < MAX_ATTEMPTS else DEAD_QUEUE
            _move(channel, queue, body, attempts)
        finally:
            close_old_connections()

    # Last step. If the process dies before this, RabbitMQ delivers again,
    # which is safe because finalize_payment is idempotent.
    channel.basic_ack(delivery_tag=method.delivery_tag)


def open_channel(url):
    connection = pika.BlockingConnection(pika.URLParameters(url))
    channel = connection.channel()
    declare_topology(channel)
    # Makes _move raise if the copy was not stored, so we do not ack.
    channel.confirm_delivery()
    # One unacknowledged message at a time.
    channel.basic_qos(prefetch_count=1)
    return connection, channel
