from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny

from concerts.filters import ConcertFilter
from concerts.models import Concert
from concerts.serializers import ConcertSerializer


class ConcertListView(ListAPIView):
    queryset = Concert.objects.select_related("salon").prefetch_related("singers")
    serializer_class = ConcertSerializer
    permission_classes = [AllowAny]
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



class ConcertDetailView(RetrieveAPIView):
    queryset = Concert.objects.select_related("salon").prefetch_related("singers")
    serializer_class = ConcertSerializer
    permission_classes = [AllowAny]