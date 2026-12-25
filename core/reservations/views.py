from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from concerts.models import Concert
from accounts.permissions import IsOrganizer
from concerts.permissions import IsConcertOwner

from reservations.serializers import GenerateConcertSeatsSerializer
from reservations.services import generate_concert_seats


class GenerateConcertSeatsView(APIView):
    permission_classes = [
        IsAuthenticated,
        IsOrganizer,
        IsConcertOwner,
    ]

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