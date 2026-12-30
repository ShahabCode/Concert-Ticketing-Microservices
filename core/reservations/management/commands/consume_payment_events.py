from django.conf import settings
from django.core.management.base import BaseCommand

from reservations.events import QUEUE, on_message, open_channel


class Command(BaseCommand):
    help = "Finalize reservations from the payment events on RabbitMQ."

    def handle(self, *args, **options):
        connection, channel = open_channel(settings.RABBITMQ_URL)
        channel.basic_consume(QUEUE, on_message_callback=on_message)
        self.stdout.write(f"Waiting for messages on {QUEUE}")
        try:
            # If the broker goes away this raises and Docker restarts us.
            channel.start_consuming()
        finally:
            if connection.is_open:
                connection.close()
