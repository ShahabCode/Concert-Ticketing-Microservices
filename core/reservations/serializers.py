from decimal import Decimal

from rest_framework import serializers
from reservations.models import ConcertSeat

class GenerateConcertSeatsSerializer(serializers.Serializer):
    prices = serializers.DictField(
        child=serializers.DecimalField(
            max_digits=10,
            decimal_places=2,
            min_value=Decimal("0.01"),
        ),
        allow_empty=False,
    )


class ConcertSeatSerializer(serializers.ModelSerializer):
    section = serializers.CharField(source="seat.section", read_only=True)
    row = serializers.CharField(source="seat.row", read_only=True)
    number = serializers.IntegerField(source="seat.number", read_only=True)

    class Meta:
        model = ConcertSeat
        fields = ["id", "section", "row", "number", "price", "status"]