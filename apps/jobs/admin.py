from django.contrib import admin

from .models import JobPosting, JobRequirement, JobSkill

admin.site.register(JobSkill)
admin.site.register(JobRequirement)
admin.site.register(JobPosting)
