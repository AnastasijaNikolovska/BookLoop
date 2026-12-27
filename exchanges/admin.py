from django.contrib import admin

from .models import Exchange


@admin.register(Exchange)
class ExchangeAdmin(admin.ModelAdmin):
    list_display = ('id', 'proposer', 'offered', 'wanted', 'receiver', 'status', 'created_at')
    list_filter = ('status',)
    list_select_related = ('proposer', 'receiver', 'offered__book', 'wanted__book')

    # Only to look at: changes go through the services.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False