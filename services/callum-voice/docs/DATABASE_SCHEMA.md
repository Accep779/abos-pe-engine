# Database Schema

## Entity Relationship Diagram

```mermaid
erDiagram
    Organization ||--o{ User : has
    Organization ||--o{ Lead : has
    Organization ||--o{ Call : has
    Organization ||--o{ Campaign : has
    Organization ||--o{ Skill : has
    Lead ||--o{ Call : generates
    Lead ||--o{ LeadNote : has
    Lead ||--o{ LeadActivity : has
    Lead ||--o{ LeadCRM : has
    Call ||--o{ CallRecording : has
    Call ||--o{ CallTranscript : has
    Campaign ||--o{ CampaignLead : has
    User ||--o{ LeadNote : creates
    User ||--o{ LeadActivity : performs
```

## Entity: Organization

**Purpose:** Multi-tenant organization/tenant

**Fields:**
| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| id | UUID | PRIMARY KEY | Unique identifier |
| name | VARCHAR(255) | NOT NULL | Organization name |
| slug | VARCHAR(100) | UNIQUE, NOT NULL | URL-friendly identifier |
| description | TEXT | | Organization description |
| timezone | VARCHAR(50) | DEFAULT 'UTC' | Timezone preference |
| locale | VARCHAR(10) | DEFAULT 'en' | Language |
| currency | VARCHAR(3) | DEFAULT 'USD' | Currency code |
| is_active | BOOLEAN | DEFAULT TRUE | Organization active |
| plan | VARCHAR(20) | DEFAULT 'free' | Pricing plan |
| max_users | INTEGER | DEFAULT 5 | User limit |
| max_calls_per_month | INTEGER | DEFAULT 1000 | Call limit |
| max_leads | INTEGER | DEFAULT 5000 | Lead limit |
| hubspot_api_key | VARCHAR(500) | | HubSpot legacy API key |
| hubspot_access_token | VARCHAR(1000) | | HubSpot OAuth token |
| pipedrive_api_key | VARCHAR(500) | | Pipedrive API key |
| salesforce_refresh_token | VARCHAR(500) | | Salesforce OAuth token |

**Indexes:**
- idx_org_slug ON slug

**Relationships:**
- has_many: User, Lead, Call, Campaign, Skill

---

## Entity: User

**Purpose:** User accounts belonging to organizations

**Fields:**
| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| id | UUID | PRIMARY KEY | Unique identifier |
| organization_id | UUID | FK → organizations.id | Tenant ID |
| email | VARCHAR(255) | UNIQUE, NOT NULL | Email address |
| hashed_password | VARCHAR(255) | NOT NULL | Argon2 hashed password |
| first_name | VARCHAR(100) | NOT NULL | First name |
| last_name | VARCHAR(100) | NOT NULL | Last name |
| phone | VARCHAR(20) | | Phone number |
| role | VARCHAR(20) | DEFAULT 'member' | owner, admin, member, viewer |
| is_active | BOOLEAN | DEFAULT TRUE | Account active |
| is_2fa_enabled | BOOLEAN | DEFAULT FALSE | Two-factor enabled |
| failed_login_attempts | INTEGER | DEFAULT 0 | Failed login count |
| locked_until | DATETIME | | Account lockout time |
| last_login_at | DATETIME | | Last login timestamp |

**Indexes:**
- idx_user_org ON organization_id
- idx_user_email ON email

**Relationships:**
- belongs_to: Organization

---

## Entity: Lead

**Purpose:** Sales leads/prospects

**Fields:**
| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| id | UUID | PRIMARY KEY | Unique identifier |
| organization_id | UUID | FK → organizations.id | Tenant ID |
| name | VARCHAR(255) | NOT NULL | Lead name |
| phone | VARCHAR(20) | NOT NULL | Phone number |
| email | VARCHAR(255) | | Email address |
| company | VARCHAR(255) | | Company name |
| title | VARCHAR(100) | | Job title |
| source | VARCHAR(50) | DEFAULT 'outbound' | Lead source |
| status | VARCHAR(20) | DEFAULT 'new' | new, contacted, qualified, etc. |
| score | INTEGER | DEFAULT 0 | Qualification score 0-100 |
| temperature | VARCHAR(10) | DEFAULT 'cold' | hot, warm, cold |
| timeline | VARCHAR(50) | | Purchase timeline |
| budget | VARCHAR(50) | | Budget range |
| decision_maker | BOOLEAN | DEFAULT FALSE | Is decision maker |
| pain_points | JSON | DEFAULT [] | Identified pain points |
| hubspot_id | VARCHAR(50) | | HubSpot contact ID |
| pipedrive_id | VARCHAR(50) | | Pipedrive person ID |
| salesforce_id | VARCHAR(50) | | Salesforce contact ID |
| assigned_to | UUID | FK → users.id | Assigned user |

**Indexes:**
- idx_lead_org ON organization_id
- idx_lead_status ON status
- idx_lead_phone ON phone

**Relationships:**
- belongs_to: Organization, User (assigned_to)
- has_many: Call, LeadNote, LeadActivity

---

## Entity: Call

**Purpose:** Phone call records

**Fields:**
| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| id | UUID | PRIMARY KEY | Unique identifier |
| organization_id | UUID | FK → organizations.id | Tenant ID |
| lead_id | UUID | FK → leads.id | Associated lead |
| status | VARCHAR(20) | NOT NULL | initiated, in_progress, completed, failed |
| direction | VARCHAR(10) | | inbound, outbound |
| twilio_sid | VARCHAR(100) | | Twilio call SID |
| started_at | DATETIME | | Call start time |
| ended_at | DATETIME | | Call end time |
| duration | INTEGER | | Duration in seconds |
| outcome | VARCHAR(50) | | qualified, not_interested, etc. |
| recording_url | VARCHAR(500) | | Call recording URL |
| transcript | TEXT | | Full transcript |
| error_message | VARCHAR(500) | | Error if failed |

**Indexes:**
- idx_call_org ON organization_id
- idx_call_lead ON lead_id
- idx_call_status ON status

**Relationships:**
- belongs_to: Organization, Lead

---

## Entity: Campaign

**Purpose:** Batch calling campaigns

**Fields:**
| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| id | UUID | PRIMARY KEY | Unique identifier |
| organization_id | UUID | FK → organizations.id | Tenant ID |
| name | VARCHAR(255) | NOT NULL | Campaign name |
| description | TEXT | | Campaign description |
| status | VARCHAR(20) | DEFAULT 'draft' | draft, scheduled, running, paused, completed |
| schedule_type | VARCHAR(20) | | immediate, scheduled |
| scheduled_at | DATETIME | | Scheduled start time |
| started_at | DATETIME | | Actual start time |
| completed_at | DATETIME | | Completion time |
| total_leads | INTEGER | DEFAULT 0 | Total leads |
| completed_calls | INTEGER | DEFAULT 0 | Completed calls |
| qualified_leads | INTEGER | DEFAULT 0 | Qualified leads |
| created_by | UUID | FK → users.id | Creator user |

**Indexes:**
- idx_campaign_org ON organization_id

**Relationships:**
- belongs_to: Organization, User

---

## Entity: LeadNote

**Purpose:** Notes attached to leads

**Fields:**
| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| id | UUID | PRIMARY KEY | Unique identifier |
| lead_id | UUID | FK → leads.id | Associated lead |
| content | TEXT | NOT NULL | Note content |
| note_type | VARCHAR(20) | DEFAULT 'general' | general, call, meeting, email |
| created_by | UUID | FK → users.id | Author |

**Relationships:**
- belongs_to: Lead, User

---

## Entity: LeadActivity

**Purpose:** Activity log for leads

**Fields:**
| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| id | UUID | PRIMARY KEY | Unique identifier |
| lead_id | UUID | FK → leads.id | Associated lead |
| activity_type | VARCHAR(50) | NOT NULL | call_made, email_sent, etc. |
| description | TEXT | | Activity description |
| metadata | JSON | DEFAULT {} | Additional metadata |
| performed_by | UUID | FK → users.id | User who performed |

**Relationships:**
- belongs_to: Lead, User

---

## Entity: Skill

**Purpose:** Custom skills for the voice agent

**Fields:**
| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| id | UUID | PRIMARY KEY | Unique identifier |
| organization_id | UUID | FK → organizations.id | Tenant ID |
| name | VARCHAR(100) | NOT NULL | Skill name |
| version | VARCHAR(20) | | Skill version |
| config | JSON | | Skill configuration |
| prompt | TEXT | | System prompt |
| is_active | BOOLEAN | DEFAULT TRUE | Skill enabled |

**Indexes:**
- idx_skill_org ON organization_id

**Relationships:**
- belongs_to: Organization
