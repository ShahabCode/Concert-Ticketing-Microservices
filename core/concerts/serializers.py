from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from concerts.models import Singer, Salon, Concert


class SingerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Singer
        fields = ["id", "name", "genre"]


class SalonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Salon
        fields = ["id", "name", "city", "address"]


class ConcertSerializer(serializers.ModelSerializer):
    salon = SalonSerializer(read_only=True)
    singers = SingerSerializer(many=True, read_only=True)

    class Meta:
        model = Concert
        fields = ["id", "title", "starts_at", "ends_at", "salon", "singers"]


class ConcertWriteSerializer(serializers.ModelSerializer):
    singer_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Singer.objects.all(),
        source="singers",
        write_only=True,
        allow_empty=False,
    )

    class Meta:
        model = Concert
        fields = [
            "id",
            "title",
            "starts_at",
            "ends_at",
            "salon",
            "singer_ids",
        ]

    def to_representation(self, instance):
        return ConcertSerializer(instance, context=self.context).data

    def validate_starts_at(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError(
                "Concert start time must be in the future."
            )
        return value

    def validate_salon(self, value):
        if self.instance and self.instance.salon != value:
            raise serializers.ValidationError(
                "Changing the salon of an existing concert is not allowed."
            )

        return value

    def validate(self, attrs):
        starts_at = attrs.get(
            "starts_at",
            getattr(self.instance, "starts_at", None),
        )
        ends_at = attrs.get(
            "ends_at",
            getattr(self.instance, "ends_at", None),
        )

        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({
                "ends_at": "Concert end time must be after start time."
            })

        return attrs

    def create(self, validated_data):
        with transaction.atomic():
            return super().create(validated_data)

    def update(self, instance, validated_data):
        with transaction.atomic():
            return super().update(instance, validated_data)