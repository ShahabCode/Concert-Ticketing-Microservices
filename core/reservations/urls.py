from django.urls import path

from reservations.views import GenerateConcertSeatsView

urlpatterns = [
    path("concerts/<int:pk>/seats/", GenerateConcertSeatsView.as_view(), name="generate-concert-seats"),
]