from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Salon(models.Model):
    name = models.CharField(max_length=100)
    city = models.CharField(max_length=100)
    address = models.CharField(max_length=500)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Seat(models.Model):
    class Section(models.TextChoices):
        FLOOR = "floor", "Floor"
        BALCONY = "balcony", "Balcony"
        VIP = "vip", "VIP"

    salon = models.ForeignKey(Salon, on_delete=models.PROTECT, related_name="seats")
    section = models.CharField(max_length=10, choices=Section.choices)
    row = models.CharField(max_length=5)
    number = models.PositiveIntegerField()

    class Meta:
        ordering = ["section", "row", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["salon", "section", "row", "number"],
                name="unique_seat_per_salon",
            ),
        ]

    def __str__(self):
        return f"{self.salon.name} - {self.section} - Row {self.row} - Seat {self.number}"


class Singer(models.Model):
    name = models.CharField(max_length=100)
    genre = models.CharField(max_length=50)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Concert(models.Model):
    title = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    salon = models.ForeignKey(Salon, on_delete=models.PROTECT, related_name="concerts")
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="organized_concerts",
    )
    singers = models.ManyToManyField(
        Singer, through="ConcertSinger", related_name="concerts"
    )

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")),
                name="concert_ends_after_start",
            ),
        ]

    def __str__(self):
        return self.title


class ConcertSinger(models.Model):
    concert = models.ForeignKey(
        Concert, on_delete=models.CASCADE, related_name="concert_singers"
    )
    singer = models.ForeignKey(
        Singer, on_delete=models.PROTECT, related_name="concert_singers"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["concert", "singer"],
                name="unique_singer_per_concert",
            ),
        ]

    def __str__(self):
        return f"{self.singer} @ {self.concert}"