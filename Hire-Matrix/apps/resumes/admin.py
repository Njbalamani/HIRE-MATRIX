from django.contrib import admin

from .models import CandidateSkill, Resume, ResumeExtraction

admin.site.register(Resume)
admin.site.register(ResumeExtraction)
admin.site.register(CandidateSkill)
