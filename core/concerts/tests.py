from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from concerts.models import Concert, ConcertSinger, Salon, Singer

User = get_user_model()


class ConcertApiTestCase(APITestCase):
    """Shared data and helpers for the concert API tests."""

    @classmethod
    def setUpTestData(cls):
        cls.organizer = User.objects.create_user(
            username="organizer",
            email="organizer@example.com",
            password="S3cure-Passw0rd!",
            role=User.Role.ORGANIZER,
        )
        cls.salon = Salon.objects.create(
            name="Azadi Hall", city="Tehran", address="1 Main St"
        )
        cls.singer_a = Singer.objects.create(name="Singer A", genre="Pop")
        cls.singer_b = Singer.objects.create(name="Singer B", genre="Rock")

    def make_concert(self, title, days_from_now, singers=()):
        starts_at = timezone.now() + timedelta(days=days_from_now)
        concert = Concert.objects.create(
            title=title,
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=3),
            salon=self.salon,
            organizer=self.organizer,
        )
        for singer in singers:
            ConcertSinger.objects.create(concert=concert, singer=singer)
        return concert


class ConcertListTests(ConcertApiTestCase):
    def setUp(self):
        self.url = reverse("concert-list")

    def test_list_is_public(self):
        self.make_concert("Concert 1", days_from_now=5)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_empty_list(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_list_is_paginated(self):
        self.make_concert("Concert 1", days_from_now=5)
        self.make_concert("Concert 2", days_from_now=6)

        response = self.client.get(self.url)

        self.assertEqual(response.data["count"], 2)
        self.assertIn("results", response.data)

    def test_concerts_are_ordered_by_start_time(self):
        self.make_concert("Later", days_from_now=10)
        self.make_concert("Sooner", days_from_now=2)

        response = self.client.get(self.url)

        titles = [item["title"] for item in response.data["results"]]
        self.assertEqual(titles, ["Sooner", "Later"])

    def test_concert_includes_salon_and_singers(self):
        self.make_concert(
            "Concert 1", days_from_now=5, singers=[self.singer_a, self.singer_b]
        )

        response = self.client.get(self.url)

        item = response.data["results"][0]
        self.assertEqual(item["salon"]["name"], "Azadi Hall")
        singer_names = {singer["name"] for singer in item["singers"]}
        self.assertEqual(singer_names, {"Singer A", "Singer B"})

    def test_organizer_is_not_exposed(self):
        self.make_concert("Concert 1", days_from_now=5)

        response = self.client.get(self.url)

        self.assertNotIn("organizer", response.data["results"][0])

    def test_number_of_queries_does_not_grow_with_concerts(self):
        for index in range(3):
            self.make_concert(
                f"Concert {index}",
                days_from_now=index + 1,
                singers=[self.singer_a, self.singer_b],
            )

        # 1 count query + 1 concerts query (with salon) + 1 singers prefetch
        with self.assertNumQueries(3):
            self.client.get(self.url)


class ConcertDetailTests(ConcertApiTestCase):
    def test_detail_is_public_and_returns_the_concert(self):
        concert = self.make_concert(
            "Concert 1", days_from_now=5, singers=[self.singer_a]
        )

        response = self.client.get(reverse("concert-detail", args=[concert.pk]))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["title"], "Concert 1")
        self.assertEqual(response.data["salon"]["city"], "Tehran")
        self.assertEqual(response.data["singers"][0]["name"], "Singer A")

    def test_unknown_concert_returns_404(self):
        response = self.client.get(reverse("concert-detail", args=[9999]))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_organizer_is_not_exposed(self):
        concert = self.make_concert("Concert 1", days_from_now=5)

        response = self.client.get(reverse("concert-detail", args=[concert.pk]))

        self.assertNotIn("organizer", response.data)

    def test_detail_uses_a_fixed_number_of_queries(self):
        concert = self.make_concert(
            "Concert 1", days_from_now=5, singers=[self.singer_a, self.singer_b]
        )

        # 1 concert query (with salon) + 1 singers prefetch
        with self.assertNumQueries(2):
            self.client.get(reverse("concert-detail", args=[concert.pk]))