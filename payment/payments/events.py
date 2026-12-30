"""Publishes Payment's events to RabbitMQ."""

import json
import logging
import uuid

import pika
from django.conf import settings
from pika.exceptions import AMQPError

logger = logging.getLogger(__name__)

EXCHANGE = "payment.events"
SUCCEEDED_KEY = "payment.succeeded"


def publish_payment_succeeded(payment_transaction):
    """Announce a successful payment. Returns False if the broker did not take it.

    Never raises for broker problems: the money is already taken and saved, so
    the caller must still get its answer.
    """
    event_id = str(uuid.uuid4())
    body = json.dumps(
        {
            "event_id": event_id,
            "reservation_id": payment_transaction.payment_request.reservation_id,
            "transaction_id": str(payment_transaction.transaction_id),
        }
    )
    parameters = pika.URLParameters(settings.RABBITMQ_URL)
    # This runs inside a gRPC call, so a broken broker must fail fast.
    parameters.socket_timeout = 1
    parameters.stack_timeout = 2
    parameters.blocked_connection_timeout = 2

    try:
        connection = pika.BlockingConnection(parameters)
        try:
            channel = connection.channel()
            channel.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
            # The broker confirms it stored the message; mandatory makes a
            # message that reaches no queue an error instead of dropping it.
            channel.confirm_delivery()
            channel.basic_publish(
                exchange=EXCHANGE,
                routing_key=SUCCEEDED_KEY,
                body=body,
                properties=pika.BasicProperties(
                    message_id=event_id,
                    content_type="application/json",
                    delivery_mode=pika.DeliveryMode.Persistent,
                ),
                mandatory=True,
            )
        finally:
            connection.close()
    except (AMQPError, OSError):
        logger.exception("Could not publish the event: %s", body)
        return False
    return True
