from django.contrib import admin

# Register your models here.
from django.contrib import admin
from .models import StaffAccount


@admin.register(StaffAccount)
class StaffAccountAdmin(admin.ModelAdmin):
    list_display = ("full_name", "user", "role", "code_used", "created_at")
    list_filter = ("role", "created_at")
    search_fields = ("full_name", "user__username")