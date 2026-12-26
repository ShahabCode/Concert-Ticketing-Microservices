from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers
from reservations.models import ConcertSeat, Reservation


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
    status = serializers.SerializerMethodField()

    class Meta:
        model = ConcertSeat
        fields = ["id", "section", "row", "number", "price", "status"]

    def get_status(self, obj):
        reservation = obj.reservation

        if (
            obj.status == ConcertSeat.Status.HELD
            and reservation.status == Reservation.Status.PENDING
            and reservation.expires_at <= timezone.now()
        ):
            return ConcertSeat.Status.AVAILABLE

        return obj.status


class ReserveSeatsSerializer(serializers.Serializer):
    seat_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )

    def validate_seat_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(
                "Duplicate seat IDs are not allowed."
            )
        return value