from django.db import transaction

from payments.models import PaymentRequest, Transaction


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
        return payment_request, payment_transaction

    payment_transaction = Transaction.objects.create(payment_request=payment_request)
    payment_request.status = PaymentRequest.Status.PENDING
    payment_request.save(update_fields=["status"])

    return payment_request, payment_transaction