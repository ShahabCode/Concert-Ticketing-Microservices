from django.urls import path

from reservations.views import ConcertSeatsView, ReservationCreateView

urlpatterns = [
    path("concerts/<int:pk>/seats/", ConcertSeatsView.as_view(), name="concert-seats"),
    path("concerts/<int:pk>/reservations/", ReservationCreateView.as_view(), name="reservation-create"),
]