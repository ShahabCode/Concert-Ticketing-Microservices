from django.core.management.base import BaseCommand

from payments.grpc_server import create_server


class Command(BaseCommand):
    help = "Run the Payment gRPC server."

    def add_arguments(self, parser):
        parser.add_argument("--address", default="[::]:50051")

    def handle(self, *args, **options):
        server, _ = create_server(options["address"])
        server.start()
        self.stdout.write(f"gRPC server listening on {options['address']}")
        server.wait_for_termination()
