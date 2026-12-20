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

