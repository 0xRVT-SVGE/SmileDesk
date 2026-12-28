from django.contrib import admin

from .models import ActType


@admin.register(ActType)
class ActTypeAdmin(admin.ModelAdmin):
    list_display = ("label", "default_price", "is_active")
    list_filter = ("is_active",)
    search_fields = ("label",)
    actions = None

    def has_delete_permission(self, request, obj=None):
        return False
