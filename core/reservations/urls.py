from django.urls import path

from reservations.views import ConcertSeatsView

urlpatterns = [
    path("concerts/<int:pk>/seats/", ConcertSeatsView.as_view(), name="concert-seats"),
]