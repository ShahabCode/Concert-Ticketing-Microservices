"""gRPC server wiring. The business part lives in grpc_servicer.py."""

from concurrent import futures

import grpc
from django.db import close_old_connections

from payments.grpc_servicer import PaymentServicer
from rpc import payment_pb2_grpc


class DatabaseConnectionInterceptor(grpc.ServerInterceptor):
    """Do for each gRPC call what Django does for each HTTP request."""

    def intercept_service(self, continuation, handler_call_details):
        handler = continuation(handler_call_details)
        if handler is None:
            return None

        def call(request, context):
            close_old_connections()
            try:
                return handler.unary_unary(request, context)
            finally:
                close_old_connections()

        return grpc.unary_unary_rpc_method_handler(
            call,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )


def create_server(address):
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=10),
        interceptors=[DatabaseConnectionInterceptor()],
    )
    payment_pb2_grpc.add_PaymentServiceServicer_to_server(PaymentServicer(), server)
    # No TLS: the port is only reachable inside the Docker network.
    port = server.add_insecure_port(address)
    return server, port
