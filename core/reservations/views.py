from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsOrganizer
from concerts.models import Concert
from concerts.permissions import IsConcertOwner
from reservations.models import ConcertSeat, Reservation
from reservations.payment_client import PaymentUnavailable, request_payment
from reservations.serializers import (
    ConcertSeatSerializer,
    GenerateConcertSeatsSerializer, ReserveSeatsSerializer,
)
from reservations.services import (
    generate_concert_seats,
    prepare_payment,
    reserve_seats,
)


class ConcertSeatsView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsOrganizer(), IsConcertOwner()]

        return [AllowAny()]

    def get(self, request, pk):
        concert = get_object_or_404(Concert, pk=pk)

        concert_seats = (
            ConcertSeat.objects
            .filter(concert=concert)
            .select_related("seat", "reservation")
            .order_by("seat__section", "seat__row", "seat__number")
        )

        return Response(ConcertSeatSerializer(concert_seats, many=True).data)

    def post(self, request, pk):
        concert = get_object_or_404(Concert, pk=pk)
        self.check_object_permissions(request, concert)

        serializer = GenerateConcertSeatsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            concert_seats = generate_concert_seats(
                concert=concert,
                prices=serializer.validated_data["prices"],
            )
        except ValidationError as error:
            raise serializers.ValidationError(error.messages)

        return Response(
            {"created_count": len(concert_seats)},
            status=status.HTTP_201_CREATED,
        )


class ReservationCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        concert = get_object_or_404(Concert, pk=pk)

        serializer = ReserveSeatsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            reservation, unavailable_ids = reserve_seats(
                user=request.user,
                concert=concert,
                seat_ids=serializer.validated_data["seat_ids"],
            )
        except ValidationError as error:
            raise serializers.ValidationError(error.messages)

        return Response(
            {
                "reservation_id": reservation.id,
                "expires_at": reservation.expires_at,
                "unavailable_seat_ids": unavailable_ids,
            },
            status=status.HTTP_201_CREATED,
        )


class ReservationPayView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        # Another user's reservation is a 404, so its existence is not revealed.
        reservation = get_object_or_404(Reservation, pk=pk, user=request.user)

        try:
            amount = prepare_payment(reservation)
        except ValidationError as error:
            raise serializers.ValidationError(error.messages)

        # Outside the transaction: no row stays locked during the network call.
        try:
            payment = request_payment(reservation.id, request.user.id, amount)
        except PaymentUnavailable:
            return Response(
                {"detail": "Payment service did not answer. Please try again."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {
                "payment_request_id": payment.payment_request_id,
                "transaction_id": payment.transaction_id,
                "status": payment.status,
            }
        )
