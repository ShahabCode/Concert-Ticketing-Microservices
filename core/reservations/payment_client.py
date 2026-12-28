"""gRPC client for the Payment service."""

import grpc
from django.conf import settings

from rpc import payment_pb2, payment_pb2_grpc

TIMEOUT_SECONDS = 5


class PaymentUnavailable(Exception):
    """No answer from Payment. The charge may or may not have happened."""


def _call(method, message):
    try:
        with grpc.insecure_channel(settings.PAYMENT_GRPC_ADDRESS) as channel:
            stub = payment_pb2_grpc.PaymentServiceStub(channel)
            return getattr(stub, method)(message, timeout=TIMEOUT_SECONDS)
    except grpc.RpcError as error:
        raise PaymentUnavailable from error


def request_payment(reservation_id, user_id, amount):
    message = payment_pb2.StartPaymentRequest(
        reservation_id=reservation_id, user_id=user_id, amount=str(amount)
    )
    return _call("StartPayment", message)


def get_payment_status(reservation_id):
    """Ask what happened to a payment, without charging. None if there is none."""
    message = payment_pb2.GetPaymentStatusRequest(reservation_id=reservation_id)
    try:
        return _call("GetPaymentStatus", message)
    except PaymentUnavailable as error:
        if error.__cause__.code() == grpc.StatusCode.NOT_FOUND:
            return None
        raise
