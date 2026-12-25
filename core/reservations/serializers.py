from decimal import Decimal

from rest_framework import serializers


class GenerateConcertSeatsSerializer(serializers.Serializer):
    prices = serializers.DictField(
        child=serializers.DecimalField(
            max_digits=10,
            decimal_places=2,
            min_value=Decimal("0.01"),
        ),
        allow_empty=False,
    )