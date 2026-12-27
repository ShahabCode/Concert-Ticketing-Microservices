from django.contrib import admin

from payments.models import PaymentRequest, Transaction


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
