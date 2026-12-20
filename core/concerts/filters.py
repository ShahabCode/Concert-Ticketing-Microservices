import django_filters

from concerts.models import Concert


class ConcertFilter(django_filters.FilterSet):
    city = django_filters.CharFilter(
        field_name="salon__city",
        lookup_expr="iexact",
    )

    singer = django_filters.NumberFilter(
        field_name="singers__id",
    )

    genre = django_filters.CharFilter(
        field_name="singers__genre",
        lookup_expr="iexact",
        distinct=True,
    )

    starts_after = django_filters.IsoDateTimeFilter(
        field_name="starts_at",
        lookup_expr="gte",
    )

    starts_before = django_filters.IsoDateTimeFilter(
        field_name="starts_at",
        lookup_expr="lte",
    )

    class Meta:
        model = Concert
        fields = []