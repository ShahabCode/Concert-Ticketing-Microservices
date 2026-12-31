"""Sends the events stored in the outbox to RabbitMQ."""

import json
import logging

import pika
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from pika.exceptions import AMQPError

from payments.models import OutboxEvent

logger = logging.getLogger(__name__)

EXCHANGE = "payment.events"
SUCCEEDED_KEY = "payment.succeeded"
BATCH_SIZE = 100


def _connect():
    parameters = pika.URLParameters(settings.RABBITMQ_URL)
    # The rows stay locked while we send, so a broken broker must fail fast.
    parameters.socket_timeout = 1
    parameters.stack_timeout = 2
    parameters.blocked_connection_timeout = 2
    return pika.BlockingConnection(parameters)


def _publish(channel, event):
    channel.basic_publish(
        exchange=EXCHANGE,
        routing_key=event.event_type,
        body=json.dumps({"event_id": str(event.event_id), **event.payload}),
        properties=pika.BasicProperties(
            message_id=str(event.event_id),
            content_type="application/json",
            delivery_mode=pika.DeliveryMode.Persistent,
        ),
        mandatory=True,
    )


@transaction.atomic
def publish_pending_events():
    """Publish unsent events, oldest first. Returns how many were sent.

    An event is marked as sent only after the broker confirmed it. If this
    process dies in between, the event is sent again: at-least-once.
    """
    # skip_locked: a second relay running now takes other rows, or none.
    events = list(
        OutboxEvent.objects.select_for_update(skip_locked=True)
        .filter(published_at__isnull=True)
        .order_by("id")[:BATCH_SIZE]
    )
    if not events:
        return 0

    sent = 0
    # Errors are caught inside the transaction, so the rows already marked stay
    # marked. The others are picked up by the next run.
    try:
        connection = _connect()
        try:
            channel = connection.channel()
            channel.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
            # Publisher confirms; with mandatory, "no queue took it" is an error.
            channel.confirm_delivery()
            for event in events:
                _publish(channel, event)
                event.published_at = timezone.now()
                event.save(update_fields=["published_at"])
                sent += 1
        finally:
            connection.close()
    except (AMQPError, OSError) as error:
        logger.warning("Outbox: sent %s of %s, will retry: %r", sent, len(events), error)
    return sent
