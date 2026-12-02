from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import (EmailVerificationToken, Report, StudentBlock, University, User)


@admin.register(University)
class UniversityAdmin(admin.ModelAdmin):
    list_display = ('name', 'email_domain')
    search_fields = ('name', 'email_domain')


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    ordering = ('email',)
    list_display = ('email', 'first_name', 'last_name', 'university',
                    'is_active', 'email_verified_at')
    list_filter = ('university', 'is_active', 'is_staff')
    search_fields = ('email', 'first_name', 'last_name', 'student_index')

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Personal info', {'fields': (
            'first_name', 'last_name', 'university', 'student_index',
            'phone_number', 'share_phone_after_confirmation')}),
        ('Status', {'fields': (
            'is_active', 'email_verified_at', 'anonymized_at')}),
        ('Permissions', {'fields': (
            'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Dates', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'first_name', 'last_name', 'university',
                       'usable_password', 'password1', 'password2'),
        }),
    )

@admin.register(StudentBlock)
class StudentBlockAdmin(admin.ModelAdmin):
    list_display = ('blocker', 'blocked', 'created_at')

@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ('id', 'reason', 'reporter', 'reported_student',
                    'status', 'created_at')
    list_filter = ('status', 'reason')
    search_fields = ('reporter__email', 'reported_student__email')
    readonly_fields = ('reporter', 'reported_student', 'listing', 'reason',
                       'details', 'created_at', 'resolved_at')


@admin.register(EmailVerificationToken)
class EmailVerificationTokenAdmin(admin.ModelAdmin):
    list_display = ('user', 'created_at', 'expires_at', 'used_at')
    readonly_fields = ('user', 'token_hash', 'created_at',
                       'expires_at', 'used_at')

    def has_add_permission(self, request):
        return False