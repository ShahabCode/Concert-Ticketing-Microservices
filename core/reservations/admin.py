from django.contrib import admin

from .models import ConcertSeat, Reservation, Ticket


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = (
        "id", "user", "concert", "status", "expires_at", "refund_required_at"
    )
    list_filter = ("status", ("refund_required_at", admin.EmptyFieldListFilter))
    list_select_related = ("user", "concert")


@admin.register(ConcertSeat)
class ConcertSeatAdmin(admin.ModelAdmin):
    list_display = ("concert", "seat", "price", "status")
    list_filter = ("status", "concert")
    list_select_related = ("concert", "seat", "seat__salon")


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("ticket_code", "concert_seat", "status", "issued_at")
    list_filter = ("status",)