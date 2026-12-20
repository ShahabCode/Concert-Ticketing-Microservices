from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.generics import ListCreateAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny
from rest_framework.filters import SearchFilter, OrderingFilter

from concerts.filters import ConcertFilter
from concerts.models import Concert
from concerts.serializers import ConcertSerializer, ConcertWriteSerializer
from accounts.permissions import IsOrganizer


class ConcertListView(ListCreateAPIView):
    queryset = (
        Concert.objects
        .select_related("salon")
        .prefetch_related("singers")
    )

    filterset_class = ConcertFilter

    search_fields = [
        "title",
        "singers__name",
        "salon__name",
    ]

    ordering_fields = [
        "starts_at",
        "title",
    ]

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsOrganizer()]

        return [AllowAny()]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ConcertWriteSerializer

        return ConcertSerializer

    def perform_create(self, serializer):
        serializer.save(organizer=self.request.user)


class ConcertDetailView(RetrieveAPIView):
    queryset = (
        Concert.objects
        .select_related("salon")
        .prefetch_related("singers")
    )
    serializer_class = ConcertSerializer
    permission_classes = [AllowAny]