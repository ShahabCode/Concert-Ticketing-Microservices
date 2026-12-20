from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny

from concerts.models import Concert
from concerts.serializers import ConcertSerializer


class ConcertListView(ListAPIView):
    queryset = Concert.objects.select_related("salon").prefetch_related("singers")
    serializer_class = ConcertSerializer
    permission_classes = [AllowAny]


class ConcertDetailView(RetrieveAPIView):
    queryset = Concert.objects.select_related("salon").prefetch_related("singers")
    serializer_class = ConcertSerializer
    permission_classes = [AllowAny]