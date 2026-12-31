from django.db import transaction

from payments.bank import charge
from payments.events import SUCCEEDED_KEY
from payments.models import OutboxEvent, PaymentRequest, Transaction


@transaction.atomic
def start_payment(reservation_id, user_id, amount):
    payment_request, _ = PaymentRequest.objects.select_for_update().get_or_create(
        reservation_id=reservation_id,
        defaults={"user_id": user_id, "amount": amount},
    )

    payment_transaction = payment_request.transactions.filter(
        status__in=[Transaction.Status.PENDING, Transaction.Status.SUCCEEDED]
    ).first()
    if payment_transaction:
        return payment_request, payment_transaction, False

    payment_transaction = Transaction.objects.create(payment_request=payment_request)
    payment_request.status = PaymentRequest.Status.PENDING
    payment_request.save(update_fields=["status"])

    return payment_request, payment_transaction, True


@transaction.atomic
def save_result(payment_transaction, result):
    payment_request = payment_transaction.payment_request

    payment_transaction.status = result
    payment_transaction.save(update_fields=["status"])

    payment_request.status = result
    payment_request.save(update_fields=["status"])

    # Transactional outbox: the result and its event are committed together.
    if result == Transaction.Status.SUCCEEDED:
        OutboxEvent.objects.create(
            event_type=SUCCEEDED_KEY,
            payload={
                "reservation_id": payment_request.reservation_id,
                "transaction_id": str(payment_transaction.transaction_id),
            },
        )

    return payment_request, payment_transaction


def get_payment_status(reservation_id):
    """Return the transaction that describes the payment, or None. Never charges."""
    transactions = Transaction.objects.filter(
        payment_request__reservation_id=reservation_id
    )
    # A successful charge wins; otherwise the latest attempt.
    return (
        transactions.filter(status=Transaction.Status.SUCCEEDED).first()
        or transactions.order_by("-id").first()
    )


def process_payment(reservation_id, user_id, amount):
    payment_request, payment_transaction, created = start_payment(
        reservation_id=reservation_id,
        user_id=user_id,
        amount=amount,
    )

    if not created:
        return payment_request, payment_transaction

    result = charge(payment_request.amount)

    return save_result(payment_transaction, result)