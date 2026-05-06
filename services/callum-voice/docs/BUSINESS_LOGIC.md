# Business Logic Documentation

## Process: Lead Qualification Flow

**Trigger:** Outbound call initiated to lead OR inbound call received

**Steps:**
1. Agent connects to LiveKit room
2. Greeting skill activates - agent introduces itself
3. Identity confirmation - caller confirms their name
4. Supervisor decides next skill based on conversation
5. Qualification skill activates - agent asks BANT questions:
   - Budget: What's your budget range?
   - Authority: Are you the decision maker?
   - Need: What problem are you solving?
   - Timeline: When are you looking to implement?
6. Score calculation - lead gets scored 0-100
7. Temperature classification:
   - Score >= 70: HOT
   - Score >= 40: WARM
   - Score < 40: COLD
8. If HOT/WARM: Trigger HubSpot sync
9. Closing skill activates - schedule follow-up or end call

**State Transitions:**
```
IDLE → GREETING → QUALIFICATION → CLOSING → COMPLETED
                      ↓
                   ESCALATED (if human handoff requested)
```

**Validation Rules:**
- Phone number must be valid E.164 format
- Lead must exist in database before call
- Organization must have credits remaining

---

## Process: Campaign Execution

**Trigger:** User starts campaign from dashboard

**Steps:**
1. Validate campaign has leads
2. Check organization call credits
3. For each lead in campaign:
   a. Create call record
   b. Initiate Twilio outbound call
   c. Connect to LiveKit agent
   d. Run qualification flow
   e. Update lead status
   f. Sync to CRM if qualified
4. Generate campaign report

**State Transitions:**
```
DRAFT → SCHEDULED → RUNNING → PAUSED → COMPLETED
                                      ↓
                                 CANCELLED
```

---

## Process: CRM Sync (HubSpot)

**Trigger:** Lead qualified with score >= 40

**Steps:**
1. Extract lead data and qualification score
2. Check if contact exists in HubSpot (by email)
3. If exists: Update contact with new data
4. If new: Create new contact
5. If enabled: Create deal with qualification data
6. Log sync status to database
7. Broadcast sync event via WebSocket

**Data Mapped:**
- Lead name → Contact first/last name
- Lead email → Contact email
- Lead phone → Contact phone
- Lead company → Contact company
- Score → Deal amount (mapped)
- Temperature → Deal stage

---

## Process: Authentication & Authorization

**Trigger:** User login or API request

**Steps:**
1. User submits email/password
2. Backend verifies credentials against database
3. Generate JWT access token (1 hour expiry)
4. Generate refresh token (7 day expiry)
5. Store session in Redis
6. Return tokens to client
7. On each request:
   - Validate JWT signature
   - Extract organization_id from token
   - Check user has required permissions
   - Apply tenant isolation

**Roles & Permissions:**
| Role | Permissions |
|------|-------------|
| owner | All permissions |
| admin | manage_users, manage_settings, run_calls |
| member | run_calls, manage_leads |
| viewer | view_only |

---

## Process: Skill Engine Execution

**Trigger:** Voice agent receives user input

**Steps:**
1. User speech converted to text via Deepgram
2. LLM (GPT-4o) processes conversation
3. LLM decides to use a tool (if applicable)
4. Tool call routed to Skill Registry
5. Skill executes with provided parameters
6. Result returned to LLM
7. LLM generates response
8. Response converted to speech via ElevenLabs
9. Audio played to user

**Skill Stack:**
- greeting: Initial greeting and identity confirmation
- qualification: BANT questioning and scoring
- closing: Schedule follow-up or end call
- hubspot_sync: Sync to CRM
- setter: Schedule appointment

---

## Object States

### Lead Status Flow
```
NEW → CONTACTED → QUALIFIED → CONVERTED
          ↓           ↓
        WARM        LOST
          ↓
        COLD
```

### Call Status Flow
```
INITIATED → IN_PROGRESS → COMPLETED
                ↓
              FAILED
```

### Campaign Status Flow
```
DRAFT → SCHEDULED → RUNNING → COMPLETED
                              ↓
           PAUSED ←──────── CANCELLED
```
