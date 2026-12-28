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
from reservations.payment_client import (
    PaymentUnavailable,
    get_payment_status,
    request_payment,
)
from reservations.serializers import (
    ConcertSeatSerializer,
    GenerateConcertSeatsSerializer, ReserveSeatsSerializer,
)
from reservations.services import (
    finalize_payment,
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

        # No transaction is open around the network calls, so no row stays locked.
        try:
            payment = None
            if reservation.payment_started_at is not None:
                # An earlier attempt may have charged the user: ask first.
                payment = get_payment_status(reservation.id)

            if payment is None or payment.status == "failed":
                amount = prepare_payment(reservation)
                payment = request_payment(reservation.id, request.user.id, amount)
        except ValidationError as error:
            raise serializers.ValidationError(error.messages)
        except PaymentUnavailable:
            return Response(
                {"detail": "Payment service did not answer. Please try again."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        response_status = status.HTTP_200_OK
        if payment.status == "succeeded":
            reservation = finalize_payment(reservation.id)
            if reservation.status != Reservation.Status.PAID:
                response_status = status.HTTP_409_CONFLICT

        return Response(
            {
                "payment_request_id": payment.payment_request_id,
                "transaction_id": payment.transaction_id,
                "status": payment.status,
                "reservation_status": reservation.status,
                "refund_required": reservation.refund_required_at is not None,
            },
            status=response_status,
        )
