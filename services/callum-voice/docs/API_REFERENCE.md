# API Reference

## Authentication

### POST /api/auth/login
**Purpose:** Authenticate user and get JWT tokens

**Request:**
```json
{
  "email": "user@example.com",
  "password": "password123"
}
```

**Response:**
```json
{
  "access_token": "eyJ...",
  "refresh_token": "eyJ...",
  "token_type": "bearer"
}
```

### POST /api/auth/register
**Purpose:** Register new organization

**Request:**
```json
{
  "email": "user@example.com",
  "password": "password123",
  "organization_name": "My Company"
}
```

**Response:**
```json
{
  "access_token": "eyJ...",
  "organization_id": "org_..."
}
```

### POST /api/auth/refresh
**Purpose:** Refresh access token

**Request:**
```json
{
  "refresh_token": "eyJ..."
}
```

## Leads

### GET /api/leads
**Purpose:** List all leads for organization

**Authentication:** Required (JWT)

**Query Parameters:**
- `page` (int): Page number
- `limit` (int): Items per page
- `status` (string): Filter by status

**Response:**
```json
{
  "items": [
    {
      "id": "lead_123",
      "name": "John Doe",
      "email": "john@example.com",
      "phone": "+1234567890",
      "status": "new",
      "organization_id": "org_123"
    }
  ],
  "total": 100,
  "page": 1,
  "limit": 20
}
```

### POST /api/leads
**Purpose:** Create new lead

**Request:**
```json
{
  "name": "John Doe",
  "email": "john@example.com",
  "phone": "+1234567890",
  "company": "Acme Inc"
}
```

### PATCH /api/leads/{id}
**Purpose:** Update lead

### DELETE /api/leads/{id}
**Purpose:** Delete lead

## Calls

### GET /api/calls
**Purpose:** List call history

**Response:**
```json
{
  "items": [
    {
      "id": "call_123",
      "lead_id": "lead_123",
      "status": "completed",
      "duration": 180,
      "outcome": "qualified",
      "created_at": "2024-01-01T00:00:00Z"
    }
  ]
}
```

### POST /api/calls/start
**Purpose:** Initiate outbound call to lead

**Request:**
```json
{
  "lead_id": "lead_123"
}
```

### GET /api/calls/{id}
**Purpose:** Get call details with transcript

## Campaigns

### GET /api/campaigns
**Purpose:** List all campaigns

### POST /api/campaigns
**Purpose:** Create new campaign

**Request:**
```json
{
  "name": "Q1 Outreach",
  "lead_ids": ["lead_1", "lead_2"],
  "schedule_type": "immediate"
}
```

### POST /api/campaigns/{id}/start
**Purpose:** Start campaign

## Organizations

### GET /api/organizations/me
**Purpose:** Get current organization details

### GET /api/organizations/me/stats
**Purpose:** Get usage statistics

**Response:**
```json
{
  "total_calls": 150,
  "qualified_leads": 45,
  "avg_call_duration": 180,
  "cost_this_month": 25.50
}
```

### PATCH /api/organizations/me
**Purpose:** Update organization settings

## Webhooks

### POST /webhooks/twilio
**Purpose:** Receive Twilio voice webhooks

**Authentication:** Twilio signature verification

### POST /webhooks/hubspot
**Purpose:** Receive HubSpot CRM webhooks

## Health & Monitoring

### GET /health
**Purpose:** Health check endpoint

**Response:**
```json
{
  "status": "healthy",
  "version": "2.0.0",
  "timestamp": "2024-01-01T00:00:00Z",
  "checks": {
    "redis": {"status": "healthy"},
    "memory": {"status": "healthy"}
  }
}
```

### GET /metrics
**Purpose:** Prometheus metrics endpoint

**Response:** Prometheus format metrics

## Status Codes

| Code | Description |
|------|-------------|
| 200 | Success |
| 201 | Created |
| 400 | Validation error |
| 401 | Unauthorized |
| 403 | Forbidden |
| 404 | Not found |
| 409 | Conflict |
| 429 | Rate limited |
| 500 | Internal server error |
