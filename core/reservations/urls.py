from django.urls import path

from reservations.views import (
    ConcertSeatsView,
    ReservationCreateView,
    ReservationPayView,
)

urlpatterns = [
    path("concerts/<int:pk>/seats/", ConcertSeatsView.as_view(), name="concert-seats"),
    path("concerts/<int:pk>/reservations/", ReservationCreateView.as_view(), name="reservation-create"),
    path("reservations/<int:pk>/pay/", ReservationPayView.as_view(), name="reservation-pay"),
]