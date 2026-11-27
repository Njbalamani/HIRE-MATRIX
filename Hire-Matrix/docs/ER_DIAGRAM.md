# ER Diagram

The diagram reflects the Django models in `apps/accounts`, `apps/core`, `apps/jobs`, `apps/resumes`, `apps/applications`, and `apps/interviews`. `TimeStampedModel` is abstract and therefore has no table; its `created_at` and `updated_at` fields appear on the concrete models that inherit it.

```mermaid
erDiagram
    User ||--o| CandidateProfile : "has"
    User ||--o| RecruiterProfile : "has"
    User ||--o{ Resume : "uploads"
    User ||--o{ CandidateSkill : "declares"
    User ||--o{ Application : "submits"
    User ||--o{ JobPosting : "recruits"
    User ||--o{ InterviewSchedule : "interviews"
    User ||--o{ InterviewSchedule : "creates"
    User ||--o{ InterviewFeedback : "submits"
    User ||--o{ ResumeExtraction : "corrects"
    User ||--o{ Notification : "receives"
    User ||--o{ Report : "generates"
    User ||--o{ AuditLog : "acts"
    Company }o--o| User : "created by"
    Company ||--o{ RecruiterProfile : "employs"
    Company ||--o{ JobPosting : "publishes"
    JobPosting ||--o{ JobRequirement : "declares"
    JobSkill ||--o{ JobRequirement : "used in"
    JobPosting }o--o{ JobSkill : "requires via JobRequirement"
    Resume ||--o| ResumeExtraction : "produces"
    Resume ||--o{ Application : "attached to"
    ResumeExtraction ||--o| Resume : "describes"
    CandidateSkill }o--|| JobSkill : "references"
    JobPosting ||--o{ Application : "receives"
    Application ||--o{ MatchAssessment : "scored by"
    Application ||--o{ InterviewSchedule : "schedules"
    InterviewSchedule ||--o{ InterviewFeedback : "receives"

    User {
        bigint id PK
        string username
        string email UK
        string role
        string phone
        string location
        string headline
        string timezone
        datetime date_joined
    }
    Company {
        bigint id PK
        string name UK
        string website
        string industry
        string company_size
        text description
        string logo
        bigint created_by FK
        datetime created_at
        datetime updated_at
    }
    CandidateProfile {
        bigint id PK
        bigint user_id FK UK
        string current_title
        text summary
        string location
        string desired_roles
        string seniority
        integer years_experience
        integer notice_period_days
        decimal salary_expectation
        boolean data_processing_consent
        boolean data_deletion_requested
    }
    RecruiterProfile {
        bigint id PK
        bigint user_id FK UK
        bigint company_id FK
        string job_title
        boolean can_publish_jobs
    }
    JobSkill {
        bigint id PK
        string name UK
        string slug UK
        string category
    }
    JobPosting {
        bigint id PK
        bigint company_id FK
        bigint recruiter_id FK
        string title
        string slug UK
        text description
        text responsibilities
        string location
        string employment_type
        string work_mode
        string seniority
        integer experience_min_years
        integer experience_max_years
        decimal salary_min
        decimal salary_max
        string status
        datetime published_at
        datetime closes_at
        integer views_count
    }
    JobRequirement {
        bigint id PK
        bigint job_id FK
        bigint skill_id FK
        string importance
        decimal weight
    }
    Resume {
        bigint id PK
        bigint candidate_id FK
        string title
        string file
        string original_name
        string content_type
        integer size_bytes
        string checksum
        text raw_text
        string status
        text error_message
        datetime parsed_at
        boolean is_primary
    }
    ResumeExtraction {
        bigint id PK
        bigint resume_id FK UK
        json skills
        json education
        json experience
        json certifications
        integer experience_years
        text summary
        json keywords
        decimal confidence
        boolean manually_corrected
        bigint corrected_by FK
        datetime corrected_at
    }
    CandidateSkill {
        bigint id PK
        bigint candidate_id FK
        bigint skill_id FK
        string source
        string proficiency
        decimal years_experience
    }
    Application {
        bigint id PK
        bigint candidate_id FK
        bigint job_id FK
        bigint resume_id FK
        text cover_letter
        string source
        string status
        datetime status_updated_at
        text recruiter_notes
    }
    MatchAssessment {
        bigint id PK
        bigint application_id FK
        decimal score
        decimal skill_score
        decimal experience_score
        decimal education_score
        decimal certification_score
        decimal similarity_score
        json matched_skills
        json missing_skills
        json relevant_experience
        json explanation
        json protected_attributes_ignored
        string model_version
        boolean is_latest
    }
    InterviewSchedule {
        bigint id PK
        bigint application_id FK
        bigint interviewer_id FK
        bigint created_by FK
        string round
        datetime scheduled_at
        integer duration_minutes
        string location
        string meeting_link
        string status
        text notes
        datetime reminder_sent_at
    }
    InterviewFeedback {
        bigint id PK
        bigint interview_id FK
        bigint interviewer_id FK
        integer rating
        integer technical_score
        integer communication_score
        text strengths
        text concerns
        string recommendation
        datetime submitted_at
    }
    AuditLog {
        bigint id PK
        bigint actor_id FK
        string action
        string model_name
        string object_id
        json detail
        string ip_address
        datetime created_at
    }
    Notification {
        bigint id PK
        bigint recipient_id FK
        string kind
        string title
        text body
        string url
        boolean is_read
        datetime read_at
    }
    Report {
        bigint id PK
        string name
        string report_type
        bigint generated_by FK
        json parameters
        json payload
        string file
        boolean is_public
    }
```

## Relationship notes

- `Application` is unique per `(candidate, job)`; `Resume` links optionally to applications through `resume_id`.
- `MatchAssessment` rows are versioned; the latest row has `is_latest=true` and stores the explanation plus ignored protected attributes.
- `CandidateSkill` is unique per `(candidate, skill, source)` with sources `resume` and `manual`.
- `JobRequirement` is the through model for `JobPosting.skills` and is unique per `(job, skill)`.
- `InterviewFeedback` is unique per `(interview, interviewer)`.
- `AuditLog.actor`, `Report.generated_by`, `Company.created_by`, interview `interviewer`, and interview `created_by` are nullable and use `SET_NULL`.
- All concrete models except `AuditLog` inherit `created_at` and `updated_at` from the abstract `TimeStampedModel`.
