from celery import shared_task

from payments.events import publish_pending_events


@shared_task
def publish_outbox():
    return publish_pending_events()
