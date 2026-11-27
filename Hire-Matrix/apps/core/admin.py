from django.contrib import admin

from .models import AuditLog, Notification, Report

admin.site.register(AuditLog)
admin.site.register(Notification)
admin.site.register(Report)
