from django.contrib import admin

from .models import InterviewFeedback, InterviewSchedule

admin.site.register(InterviewSchedule)
admin.site.register(InterviewFeedback)
