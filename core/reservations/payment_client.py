"""gRPC client for the Payment service."""

import grpc
from django.conf import settings

from rpc import payment_pb2, payment_pb2_grpc

TIMEOUT_SECONDS = 5


class PaymentUnavailable(Exception):
    """No answer from Payment. The charge may or may not have happened."""


def request_payment(reservation_id, user_id, amount):
    message = payment_pb2.StartPaymentRequest(
        reservation_id=reservation_id, user_id=user_id, amount=str(amount)
    )
    try:
        with grpc.insecure_channel(settings.PAYMENT_GRPC_ADDRESS) as channel:
            stub = payment_pb2_grpc.PaymentServiceStub(channel)
            return stub.StartPayment(message, timeout=TIMEOUT_SECONDS)
    except grpc.RpcError as error:
        raise PaymentUnavailable from error
