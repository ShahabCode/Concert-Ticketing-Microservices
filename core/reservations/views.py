from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsOrganizer
from concerts.models import Concert
from concerts.permissions import IsConcertOwner
from reservations.models import ConcertSeat
from reservations.serializers import (
    ConcertSeatSerializer,
    GenerateConcertSeatsSerializer,
)
from reservations.services import generate_concert_seats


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
            .select_related("seat")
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