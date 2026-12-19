from django.contrib import admin

from .models import Concert, ConcertSinger, Salon, Seat, Singer


@admin.register(Salon)
class SalonAdmin(admin.ModelAdmin):
    list_display = ("name", "city")
    search_fields = ("name", "city")


@admin.register(Seat)
class SeatAdmin(admin.ModelAdmin):
    list_display = ("salon", "section", "row", "number")
    list_filter = ("salon", "section")
    list_select_related = ("salon",)


@admin.register(Singer)
class SingerAdmin(admin.ModelAdmin):
    list_display = ("name", "genre")
    search_fields = ("name",)


class ConcertSingerInline(admin.TabularInline):
    model = ConcertSinger
    extra = 1  # number of empty rows shown


@admin.register(Concert)
class ConcertAdmin(admin.ModelAdmin):
    list_display = ("title", "salon", "organizer", "starts_at")
    list_filter = ("salon",)
    search_fields = ("title",)
    list_select_related = ("salon", "organizer")
    inlines = [ConcertSingerInline]