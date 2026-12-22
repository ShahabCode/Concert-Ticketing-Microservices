from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from unittest import mock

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
        cls.customer = User.objects.create_user(
            username="customer",
            email="customer@example.com",
            password="S3cure-Passw0rd!",
        )
        cls.salon = Salon.objects.create(
            name="Azadi Hall", city="Tehran", address="1 Main St"
        )
        cls.other_salon = Salon.objects.create(
            name="Naghsh Hall", city="Isfahan", address="2 Side St"
        )
        cls.singer_a = Singer.objects.create(name="Singer A", genre="Pop")
        cls.singer_b = Singer.objects.create(name="Singer B", genre="Rock")
        cls.singer_c = Singer.objects.create(name="Singer C", genre="Pop")

    def make_concert(self, title, days_from_now, singers=(), salon=None):
        starts_at = timezone.now() + timedelta(days=days_from_now)
        concert = Concert.objects.create(
            title=title,
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=3),
            salon=salon or self.salon,
            organizer=self.organizer,
        )
        for singer in singers:
            ConcertSinger.objects.create(concert=concert, singer=singer)
        return concert

    @staticmethod
    def titles(response):
        return [item["title"] for item in response.data["results"]]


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



class ConcertSearchTests(ConcertApiTestCase):
    def setUp(self):
        self.url = reverse("concert-list")

    def test_search_by_title(self):
        self.make_concert("Rock Night", days_from_now=5)
        self.make_concert("Pop Party", days_from_now=6)

        response = self.client.get(self.url, {"search": "rock"})

        self.assertEqual(self.titles(response), ["Rock Night"])

    def test_search_by_singer_name(self):
        zebra = Singer.objects.create(name="Zebra", genre="Jazz")
        self.make_concert("Jazz Evening", days_from_now=5, singers=[zebra])
        self.make_concert("Other", days_from_now=6, singers=[self.singer_a])

        response = self.client.get(self.url, {"search": "zebra"})

        self.assertEqual(self.titles(response), ["Jazz Evening"])

    def test_search_by_salon_name(self):
        self.make_concert("In Tehran", days_from_now=5)
        self.make_concert("In Isfahan", days_from_now=6, salon=self.other_salon)

        response = self.client.get(self.url, {"search": "naghsh"})

        self.assertEqual(self.titles(response), ["In Isfahan"])

    def test_search_without_match_returns_empty_list(self):
        self.make_concert("Rock Night", days_from_now=5)

        response = self.client.get(self.url, {"search": "nothing-matches"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)

    def test_search_does_not_return_duplicates(self):
        duo_one = Singer.objects.create(name="Duo One", genre="Pop")
        duo_two = Singer.objects.create(name="Duo Two", genre="Pop")
        self.make_concert("Evening Show", days_from_now=5, singers=[duo_one, duo_two])

        response = self.client.get(self.url, {"search": "duo"})

        self.assertEqual(response.data["count"], 1)


class ConcertFilterTests(ConcertApiTestCase):
    def setUp(self):
        self.url = reverse("concert-list")

    def test_filter_by_city_ignores_case(self):
        self.make_concert("In Tehran", days_from_now=5)
        self.make_concert("In Isfahan", days_from_now=6, salon=self.other_salon)

        response = self.client.get(self.url, {"city": "isfahan"})

        self.assertEqual(self.titles(response), ["In Isfahan"])

    def test_filter_by_singer_id(self):
        self.make_concert("With A", days_from_now=5, singers=[self.singer_a])
        self.make_concert("With B", days_from_now=6, singers=[self.singer_b])

        response = self.client.get(self.url, {"singer": self.singer_a.pk})

        self.assertEqual(self.titles(response), ["With A"])

    def test_filter_by_genre_ignores_case(self):
        self.make_concert("Pop Show", days_from_now=5, singers=[self.singer_a])
        self.make_concert("Rock Show", days_from_now=6, singers=[self.singer_b])

        response = self.client.get(self.url, {"genre": "pop"})

        self.assertEqual(self.titles(response), ["Pop Show"])

    def test_genre_filter_does_not_return_duplicates(self):
        self.make_concert(
            "Double Pop", days_from_now=5, singers=[self.singer_a, self.singer_c]
        )

        response = self.client.get(self.url, {"genre": "Pop"})

        self.assertEqual(response.data["count"], 1)

    def test_filter_by_starts_after(self):
        self.make_concert("Sooner", days_from_now=2)
        self.make_concert("Later", days_from_now=10)
        threshold = timezone.now() + timedelta(days=5)

        response = self.client.get(self.url, {"starts_after": threshold.isoformat()})

        self.assertEqual(self.titles(response), ["Later"])

    def test_filter_by_starts_before(self):
        self.make_concert("Sooner", days_from_now=2)
        self.make_concert("Later", days_from_now=10)
        threshold = timezone.now() + timedelta(days=5)

        response = self.client.get(self.url, {"starts_before": threshold.isoformat()})

        self.assertEqual(self.titles(response), ["Sooner"])

    def test_filters_can_be_combined(self):
        self.make_concert("Tehran Pop", days_from_now=5, singers=[self.singer_a])
        self.make_concert("Tehran Rock", days_from_now=6, singers=[self.singer_b])
        self.make_concert(
            "Isfahan Pop",
            days_from_now=7,
            singers=[self.singer_a],
            salon=self.other_salon,
        )

        response = self.client.get(self.url, {"city": "Tehran", "genre": "Pop"})

        self.assertEqual(self.titles(response), ["Tehran Pop"])

    def test_invalid_filter_value_returns_400(self):
        response = self.client.get(self.url, {"singer": "abc"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class ConcertOrderingTests(ConcertApiTestCase):
    def setUp(self):
        self.url = reverse("concert-list")
        self.make_concert("B Concert", days_from_now=2)
        self.make_concert("A Concert", days_from_now=10)

    def test_default_order_is_by_start_time(self):
        response = self.client.get(self.url)

        self.assertEqual(self.titles(response), ["B Concert", "A Concert"])

    def test_order_by_start_time_descending(self):
        response = self.client.get(self.url, {"ordering": "-starts_at"})

        self.assertEqual(self.titles(response), ["A Concert", "B Concert"])

    def test_order_by_title(self):
        response = self.client.get(self.url, {"ordering": "title"})

        self.assertEqual(self.titles(response), ["A Concert", "B Concert"])

    def test_unsupported_ordering_field_is_ignored(self):
        response = self.client.get(self.url, {"ordering": "organizer"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.titles(response), ["B Concert", "A Concert"])


class ConcertCreateTests(ConcertApiTestCase):
    def setUp(self):
        self.url = reverse("concert-list")
        starts_at = timezone.now() + timedelta(days=10)
        self.payload = {
            "title": "New Concert",
            "starts_at": starts_at.isoformat(),
            "ends_at": (starts_at + timedelta(hours=3)).isoformat(),
            "salon": self.salon.pk,
            "singer_ids": [self.singer_a.pk],
        }

    def test_organizer_can_create_concert(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        concert = Concert.objects.get(title="New Concert")
        self.assertEqual(concert.salon, self.salon)

    def test_organizer_comes_from_logged_in_user_not_from_input(self):
        other = User.objects.create_user(
            username="other",
            email="other@example.com",
            password="S3cure-Passw0rd!",
            role=User.Role.ORGANIZER,
        )
        self.client.force_authenticate(user=self.organizer)
        payload = {**self.payload, "organizer": other.pk}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        concert = Concert.objects.get(title="New Concert")
        self.assertEqual(concert.organizer, self.organizer)

    def test_anonymous_user_cannot_create_concert(self):
        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(Concert.objects.exists())

    def test_customer_cannot_create_concert(self):
        self.client.force_authenticate(user=self.customer)

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Concert.objects.exists())

    def test_admin_role_cannot_create_concert_through_the_api(self):
        admin_user = User.objects.create_user(
            username="admin-role",
            email="admin-role@example.com",
            password="S3cure-Passw0rd!",
            role=User.Role.ADMIN,
        )
        self.client.force_authenticate(user=admin_user)

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_start_time_in_the_past_is_rejected(self):
        self.client.force_authenticate(user=self.organizer)
        starts_at = timezone.now() - timedelta(days=1)
        payload = {
            **self.payload,
            "starts_at": starts_at.isoformat(),
            "ends_at": (starts_at + timedelta(hours=3)).isoformat(),
        }

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("starts_at", response.data)
        self.assertFalse(Concert.objects.exists())

    def test_end_time_before_start_time_is_rejected(self):
        self.client.force_authenticate(user=self.organizer)
        starts_at = timezone.now() + timedelta(days=10)
        payload = {
            **self.payload,
            "starts_at": starts_at.isoformat(),
            "ends_at": (starts_at - timedelta(hours=1)).isoformat(),
        }

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("ends_at", response.data)

    def test_end_time_equal_to_start_time_is_rejected(self):
        self.client.force_authenticate(user=self.organizer)
        payload = {**self.payload, "ends_at": self.payload["starts_at"]}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("ends_at", response.data)

    def test_unknown_salon_is_rejected(self):
        self.client.force_authenticate(user=self.organizer)
        payload = {**self.payload, "salon": 9999}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("salon", response.data)

    def test_missing_required_fields_are_rejected(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.post(self.url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        for field in ("title", "starts_at", "ends_at", "salon"):
            self.assertIn(field, response.data)

    def test_created_concert_is_visible_in_the_public_list(self):
        self.client.force_authenticate(user=self.organizer)
        self.client.post(self.url, self.payload, format="json")
        self.client.force_authenticate(user=None)

        response = self.client.get(self.url)

        self.assertEqual(self.titles(response), ["New Concert"])

    def test_concert_is_created_with_its_singers(self):
        self.client.force_authenticate(user=self.organizer)
        payload = {**self.payload, "singer_ids": [self.singer_a.pk, self.singer_b.pk]}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        concert = Concert.objects.get(title="New Concert")
        self.assertEqual(set(concert.singers.all()), {self.singer_a, self.singer_b})

    def test_response_is_the_full_concert_representation(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.post(self.url, self.payload, format="json")

        self.assertIn("id", response.data)
        self.assertEqual(response.data["salon"]["name"], "Azadi Hall")
        self.assertEqual(response.data["singers"][0]["name"], "Singer A")
        self.assertNotIn("singer_ids", response.data)
        self.assertNotIn("organizer", response.data)

    def test_empty_singer_list_is_rejected(self):
        self.client.force_authenticate(user=self.organizer)
        payload = {**self.payload, "singer_ids": []}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("singer_ids", response.data)
        self.assertFalse(Concert.objects.exists())

    def test_unknown_singer_is_rejected(self):
        self.client.force_authenticate(user=self.organizer)
        payload = {**self.payload, "singer_ids": [9999]}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("singer_ids", response.data)
        self.assertFalse(Concert.objects.exists())

    def test_duplicate_singer_ids_are_stored_once(self):
        self.client.force_authenticate(user=self.organizer)
        payload = {**self.payload, "singer_ids": [self.singer_a.pk, self.singer_a.pk]}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ConcertSinger.objects.count(), 1)

    def test_concert_is_not_saved_if_linking_singers_fails(self):
        self.client.force_authenticate(user=self.organizer)

        # Simulate a failure in the second write (the singer links).
        with mock.patch(
            "django.db.models.query.QuerySet.bulk_create",
            side_effect=RuntimeError("boom"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(self.url, self.payload, format="json")

        self.assertFalse(Concert.objects.exists())


class ConcertUpdateTests(ConcertApiTestCase):
    def setUp(self):
        self.concert = self.make_concert(
            "Original Concert",
            days_from_now=10,
            singers=[self.singer_a],
        )
        self.url = reverse("concert-detail", args=[self.concert.pk])

        self.payload = {
            "title": "Updated Concert",
            "starts_at": (
                timezone.now() + timedelta(days=15)
            ).isoformat(),
            "ends_at": (
                timezone.now() + timedelta(days=15, hours=3)
            ).isoformat(),
            "salon": self.salon.pk,
            "singer_ids": [self.singer_a.pk, self.singer_b.pk],
        }

    def test_owner_organizer_can_update_concert(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.put(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.concert.refresh_from_db()
        self.assertEqual(self.concert.title, "Updated Concert")

    def test_non_owner_organizer_cannot_update_concert(self):
        other_organizer = User.objects.create_user(
            username="other",
            email="other@example.com",
            password="S3cure-Passw0rd!",
            role=User.Role.ORGANIZER,
        )
        self.client.force_authenticate(user=other_organizer)

        response = self.client.put(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_customer_cannot_update_concert(self):
        self.client.force_authenticate(user=self.customer)

        response = self.client.put(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_anonymous_user_cannot_update_concert(self):
        response = self.client.put(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_owner_can_partially_update_concert(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.patch(
            self.url,
            {"title": "Patched Concert"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.concert.refresh_from_db()
        self.assertEqual(self.concert.title, "Patched Concert")

    def test_update_response_contains_nested_data(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.put(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["salon"]["name"], "Azadi Hall")

        singer_names = {
            singer["name"] for singer in response.data["singers"]
        }
        self.assertEqual(singer_names, {"Singer A", "Singer B"})

        self.assertNotIn("singer_ids", response.data)
        self.assertNotIn("organizer", response.data)

    def test_update_can_change_singers(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.patch(
            self.url,
            {"singer_ids": [self.singer_b.pk, self.singer_c.pk]},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.concert.refresh_from_db()
        self.assertEqual(
            set(self.concert.singers.all()),
            {self.singer_b, self.singer_c},
        )

    def test_changing_salon_is_rejected(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.patch(
            self.url,
            {"salon": self.other_salon.pk},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("salon", response.data)

        self.concert.refresh_from_db()
        self.assertEqual(self.concert.salon, self.salon)

    def test_empty_singer_list_is_rejected(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.patch(
            self.url,
            {"singer_ids": []},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("singer_ids", response.data)

    def test_unknown_singer_is_rejected(self):
        self.client.force_authenticate(user=self.organizer)

        response = self.client.patch(
            self.url,
            {"singer_ids": [9999]},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("singer_ids", response.data)

    def test_update_is_rolled_back_if_linking_singers_fails(self):
        self.client.force_authenticate(user=self.organizer)

        payload = {
            "title": "Changed Title",
            "singer_ids": [self.singer_b.pk],
        }

        with mock.patch(
            "django.db.models.query.QuerySet.bulk_create",
            side_effect=RuntimeError("boom"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.patch(
                    self.url, payload, format="json"
                )

        self.concert.refresh_from_db()

        self.assertEqual(self.concert.title, "Original Concert")
        self.assertEqual(
            set(self.concert.singers.all()),
            {self.singer_a},
        )