from django.contrib import admin

from payments.models import OutboxEvent, PaymentRequest, Transaction


@admin.register(PaymentRequest)
class PaymentRequestAdmin(admin.ModelAdmin):
    list_display = ["id", "reservation_id", "user_id", "amount", "status", "created_at"]
    list_filter = ["status"]
    search_fields = ["reservation_id", "user_id"]


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ["transaction_id", "payment_request", "status", "created_at"]
    list_filter = ["status"]
    list_select_related = ["payment_request"]


@admin.register(OutboxEvent)
class OutboxEventAdmin(admin.ModelAdmin):
    list_display = ["event_id", "event_type", "created_at", "published_at"]
    list_filter = ["event_type", ("published_at", admin.EmptyFieldListFilter)]
