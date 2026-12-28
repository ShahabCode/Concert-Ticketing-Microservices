from decimal import Decimal

from payments.services import process_payment
from rpc import payment_pb2, payment_pb2_grpc


class PaymentServicer(payment_pb2_grpc.PaymentServiceServicer):
    def StartPayment(self, request, context):
        payment_request, payment_transaction = process_payment(
            reservation_id=request.reservation_id,
            user_id=request.user_id,
            amount=Decimal(request.amount),
        )

        return payment_pb2.StartPaymentResponse(
            payment_request_id=payment_request.id,
            transaction_id=str(payment_transaction.transaction_id),
            status=payment_transaction.status,
        )