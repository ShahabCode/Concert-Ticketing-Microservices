from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()

STRONG_PASSWORD = "S3cure-Passw0rd!"


class RegisterTests(APITestCase):
    def setUp(self):
        self.url = reverse("register")
        self.payload = {
            "username": "alice",
            "email": "alice@example.com",
            "password": STRONG_PASSWORD,
        }

    def test_register_creates_customer(self):
        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["email"], "alice@example.com")
        user = User.objects.get(username="alice")
        self.assertEqual(user.role, User.Role.CUSTOMER)

    def test_password_is_hashed_and_not_returned(self):
        response = self.client.post(self.url, self.payload, format="json")

        self.assertNotIn("password", response.data)
        user = User.objects.get(username="alice")
        self.assertNotEqual(user.password, STRONG_PASSWORD)
        self.assertTrue(user.check_password(STRONG_PASSWORD))

    def test_role_in_request_is_ignored(self):
        payload = {**self.payload, "role": User.Role.ADMIN}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(username="alice")
        self.assertEqual(user.role, User.Role.CUSTOMER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_weak_password_is_rejected(self):
        payload = {**self.payload, "password": "123"}

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)
        self.assertFalse(User.objects.filter(username="alice").exists())

    def test_duplicate_email_is_rejected(self):
        User.objects.create_user(
            username="bob", email="alice@example.com", password=STRONG_PASSWORD
        )

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    def test_duplicate_username_is_rejected(self):
        User.objects.create_user(
            username="alice", email="other@example.com", password=STRONG_PASSWORD
        )

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("username", response.data)

    def test_missing_required_fields_are_rejected(self):
        response = self.client.post(self.url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        for field in ("username", "email", "password"):
            self.assertIn(field, response.data)


class LoginTests(APITestCase):
    def setUp(self):
        self.url = reverse("token_obtain_pair")
        self.user = User.objects.create_user(
            username="alice", email="alice@example.com", password=STRONG_PASSWORD
        )

    def test_login_returns_access_and_refresh_tokens(self):
        credentials = {"username": "alice", "password": STRONG_PASSWORD}

        response = self.client.post(self.url, credentials, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_wrong_password_is_rejected(self):
        credentials = {"username": "alice", "password": "wrong-password"}

        response = self.client.post(self.url, credentials, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertNotIn("access", response.data)

    def test_unknown_user_is_rejected(self):
        credentials = {"username": "ghost", "password": STRONG_PASSWORD}

        response = self.client.post(self.url, credentials, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_inactive_user_cannot_login(self):
        self.user.is_active = False
        self.user.save()
        credentials = {"username": "alice", "password": STRONG_PASSWORD}

        response = self.client.post(self.url, credentials, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class TokenRefreshTests(APITestCase):
    def setUp(self):
        self.url = reverse("token_refresh")
        User.objects.create_user(
            username="alice", email="alice@example.com", password=STRONG_PASSWORD
        )
        login = self.client.post(
            reverse("token_obtain_pair"),
            {"username": "alice", "password": STRONG_PASSWORD},
            format="json",
        )
        self.access = login.data["access"]
        self.refresh = login.data["refresh"]

    def test_refresh_returns_new_access_token(self):
        response = self.client.post(self.url, {"refresh": self.refresh}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)

    def test_invalid_refresh_token_is_rejected(self):
        response = self.client.post(self.url, {"refresh": "not-a-token"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_access_token_cannot_be_used_as_refresh_token(self):
        response = self.client.post(self.url, {"refresh": self.access}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class RegisterThenLoginFlowTests(APITestCase):
    def test_new_user_can_register_and_then_login(self):
        register = self.client.post(
            reverse("register"),
            {"username": "alice", "email": "alice@example.com", "password": STRONG_PASSWORD},
            format="json",
        )
        self.assertEqual(register.status_code, status.HTTP_201_CREATED)

        login = self.client.post(
            reverse("token_obtain_pair"),
            {"username": "alice", "password": STRONG_PASSWORD},
            format="json",
        )

        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertIn("access", login.data)


    class MeTests(APITestCase):
        def setUp(self):
            self.url = reverse("me")
            self.user = User.objects.create_user(
                username="alice",
                email="alice@example.com",
                password=STRONG_PASSWORD,
                first_name="Alice",
            )

        def _get_access_token(self, username="alice"):
            response = self.client.post(
                reverse("token_obtain_pair"),
                {"username": username, "password": STRONG_PASSWORD},
                format="json",
            )
            return response.data["access"]

        def test_anonymous_user_is_rejected(self):
            response = self.client.get(self.url)

            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        def test_invalid_token_is_rejected(self):
            self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-token")

            response = self.client.get(self.url)

            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        def test_authenticated_user_gets_own_profile(self):
            token = self._get_access_token()
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

            response = self.client.get(self.url)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response.data["username"], "alice")
            self.assertEqual(response.data["first_name"], "Alice")
            self.assertEqual(response.data["role"], User.Role.CUSTOMER)
            self.assertNotIn("password", response.data)

        def test_user_only_sees_own_data(self):
            User.objects.create_user(
                username="bob", email="bob@example.com", password=STRONG_PASSWORD
            )
            token = self._get_access_token("bob")
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

            response = self.client.get(self.url)

            self.assertEqual(response.data["username"], "bob")