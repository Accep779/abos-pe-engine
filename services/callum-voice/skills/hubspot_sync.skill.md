---
name: hubspot_sync
version: 1.0.0
description: Syncs lead data with HubSpot CRM automatically
excels_in: Eliminating manual data entry, ensuring CRM hygiene, real-time lead updates.
ideal_customer: Teams using HubSpot, data-driven sales organizations.
category: Toolkit
dependencies:
  - qualification
triggers:
  - lead.qualified
  - call.completed
  - lead.updated
requires_state:
  - caller_name
  - qualification_data
produces_state:
  - hubspot_synced
  - hubspot_contact_id
  - hubspot_deal_id
permissions:
  - read:leads
  - write:leads
  - read:integrations
config:
  sync_mode: realtime  # realtime, batch, manual
  create_deals: true
  deal_pipeline: default
  deal_stage: new
  assign_owner: true
  sync_qualification_data: true
  sync_call_transcripts: false
---

# HubSpot Sync Skill

Automatically synchronizes lead and call data with HubSpot CRM. Creates or updates contacts, creates deals for qualified leads, and logs call activities.

## When This Skill Runs

Triggered by:
- `lead.qualified` - A lead completes qualification
- `call.completed` - A call ends with new data
- `lead.updated` - Lead data is manually updated

## Sync Behavior

### Contact Sync
1. Checks if contact exists in HubSpot by email or phone
2. If exists: Updates contact properties
3. If not exists: Creates new contact
4. Stores HubSpot contact ID in lead record

### Deal Creation (for qualified leads)
1. If lead score >= qualification threshold:
   - Creates deal in specified pipeline/stage
   - Associates deal with contact
   - Sets deal amount from qualification data (if available)
2. If deal already exists: Updates deal stage/properties

### Activity Logging
- Logs call as engagement in HubSpot
- Adds qualification notes as contact note
- Records deal stage changes

## Tools

### find_hubspot_contact

Searches for existing contact in HubSpot.

**Parameters:**
- `email` (string, optional): Email to search
- `phone` (string, optional): Phone to search
- `first_name` (string, optional): First name
- `last_name` (string, optional): Last name

**Returns:**
```json
{
  "found": true,
  "contact_id": "12345",
  "properties": {
    "firstname": "John",
    "lastname": "Smith",
    "email": "john@example.com"
  }
}
```

### create_hubspot_contact

Creates a new contact in HubSpot.

**Parameters:**
- `properties` (object, required): Contact properties
  - `firstname`
  - `lastname`
  - `email`
  - `phone`
  - `company`
  - `jobtitle`
  - Custom properties

**Returns:**
```json
{
  "created": true,
  "contact_id": "12345",
  "portal_id": "1234567"
}
```

### update_hubspot_contact

Updates an existing HubSpot contact.

**Parameters:**
- `contact_id` (string, required): HubSpot contact ID
- `properties` (object, required): Properties to update

**Returns:**
```json
{
  "updated": true,
  "contact_id": "12345"
}
```

### create_hubspot_deal

Creates a deal in HubSpot for a qualified lead.

**Parameters:**
- `contact_id` (string, required): Associated contact ID
- `dealname` (string, required): Deal name
- `amount` (number, optional): Deal amount
- `pipeline` (string, optional): Pipeline ID
- `dealstage` (string, optional): Stage ID
- `closedate` (string, optional): Expected close date
- `custom_properties` (object, optional): Custom deal properties

**Returns:**
```json
{
  "created": true,
  "deal_id": "67890",
  "pipeline": "default",
  "stage": "appointmentscheduled"
}
```

### log_hubspot_engagement

Logs a call or activity to HubSpot.

**Parameters:**
- `contact_id` (string, required): Contact to associate
- `deal_id` (string, optional): Deal to associate
- `engagement_type` (string): CALL, EMAIL, MEETING, NOTE
- `timestamp` (string): ISO timestamp
- `duration_ms` (number, optional): Call duration
- `notes` (string): Activity notes
- `outcome` (string): Connected, No Answer, Left Voicemail, etc.

**Returns:**
```json
{
  "logged": true,
  "engagement_id": "abc123"
}
```

## Configuration

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `sync_mode` | string | "realtime" | When to sync: realtime, batch, manual |
| `create_deals` | boolean | true | Auto-create deals for qualified leads |
| `deal_pipeline` | string | "default" | Pipeline for new deals |
| `deal_stage` | string | "new" | Initial stage for deals |
| `assign_owner` | boolean | true | Assign to sales rep |
| `sync_qualification_data` | boolean | true | Sync BANT data to custom properties |
| `sync_call_transcripts` | boolean | false | Include transcript in notes |

## State Schema

### Produced State
```yaml
hubspot_synced: boolean              # Whether last sync succeeded
hubspot_contact_id: string           # HubSpot contact ID
hubspot_deal_id: string              # HubSpot deal ID (if created)
hubspot_last_sync: timestamp         # Last successful sync time
hubspot_sync_error: string           # Error message if failed
```

## Property Mapping

### Lead to Contact Mapping
| Lead Field | HubSpot Property | Notes |
|------------|------------------|-------|
| `name` | `firstname`, `lastname` | Parsed from full name |
| `email` | `email` | Primary identifier |
| `phone` | `phone` | Normalized format |
| `company` | `company` | Company name |
| `title` | `jobtitle` | Job title |
| `score` | `lead_score` | Qualification score (0-100) |
| `temperature` | `lead_temperature` | hot, warm, cold |
| `status` | `lifecyclestage` | subscriber, lead, opportunity, customer |

### Qualification to Custom Properties
| Qualification | HubSpot Property |
|---------------|------------------|
| `bant_data.budget` | `qualification_budget__c` |
| `bant_data.authority` | `qualification_authority__c` |
| `bant_data.need` | `qualification_need__c` |
| `bant_data.timeline` | `qualification_timeline__c` |
| `qualification_score` | `qualification_score__c` |

## Error Handling

### API Rate Limits
- Implements exponential backoff (1s, 2s, 4s, 8s)
- Queues failed syncs for retry
- Logs rate limit events

### Authentication Failures
- Alerts admin if HubSpot token expired
- Stores failed syncs for manual retry
- Falls back to local-only mode

### Partial Syncs
- Continues if contact update fails
- Logs which operations succeeded/failed
- Allows manual retry from dashboard

## Metrics

- `hubspot.syncs_total` - Total sync attempts
- `hubspot.syncs_successful` - Successful syncs
- `hubspot.syncs_failed` - Failed syncs
- `hubspot.contacts_created` - New contacts created
- `hubspot.contacts_updated` - Contacts updated
- `hubspot.deals_created` - Deals created
- `hubspot.api_calls` - API calls made

## Events

### Emits
- `crm.synced` - Sync completed successfully
- `crm.sync_failed` - Sync failed (with error details)
- `crm.contact_created` - New contact created
- `crm.deal_created` - New deal created

### Listens
- `lead.qualified` - Sync qualified lead
- `call.completed` - Log call activity
- `lead.updated` - Sync updated data

## Testing

### Test Mode
Set `config.test_mode: true` to:
- Log what would be synced without making API calls
- Validate property mappings
- Check API rate limits

### Manual Sync Trigger
POST to `/api/integrations/hubspot/sync` with:
```json
{
  "lead_id": "uuid",
  "sync_options": {
    "force_update": true,
    "create_deal": false
  }
}
```

## Changelog

### v1.0.0 (2024-02-15)
- Initial HubSpot integration
- Contact create/update
- Deal creation for qualified leads
- Activity logging
- Property mapping system
