from decimal import Decimal

from payments.models import Transaction


def charge(amount):
    """Fake bank gateway: the cents of the amount decide the answer.

    x.01 -> declined, x.02 -> no answer (stays pending), anything else -> success.
    No money moves.
    """
    cents = amount % 1

    if cents == Decimal("0.01"):
        return Transaction.Status.FAILED
    if cents == Decimal("0.02"):
        return Transaction.Status.PENDING
    return Transaction.Status.SUCCEEDED