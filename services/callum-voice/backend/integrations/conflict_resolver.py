#!/usr/bin/env python3
"""
Conflict Resolution Service
Handles data conflicts between local DB and CRMs
"""
from datetime import datetime
from typing import Optional, Dict, Any, List
from enum import Enum
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from models.crm_sync import CRMSyncLog, CRMConnection
from models.lead import Lead


class ConflictStrategy(Enum):
    """Conflict resolution strategies."""
    LAST_WRITE_WINS = "last_write_wins"  # Most recent timestamp wins
    CRM_WINS = "crm_wins"  # CRM data always takes precedence
    LOCAL_WINS = "local_wins"  # Local data always takes precedence
    MANUAL = "manual"  # Queue for manual review
    MERGE = "merge"  # Attempt to merge non-conflicting fields


class ConflictDetector:
    """Detects conflicts between local and CRM data."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def detect_conflict(
        self,
        organization_id: str,
        crm_type: str,
        entity_type: str,
        entity_id: str,
        local_data: Dict[str, Any],
        crm_data: Dict[str, Any],
        crm_last_modified: Optional[datetime] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Detect if there's a conflict between local and CRM data.

        Returns conflict info if detected, None if no conflict.
        """
        # Get local entity's last update
        local_last_modified = local_data.get("updated_at")
        if isinstance(local_last_modified, str):
            local_last_modified = datetime.fromisoformat(local_last_modified.replace("Z", "+00:00"))

        # Compare timestamps
        if crm_last_modified and local_last_modified:
            time_diff = abs((crm_last_modified - local_last_modified).total_seconds())
            # If both modified within 5 seconds of each other, likely not a conflict
            if time_diff < 5:
                return None

        # Find fields with different values
        conflicts = []
        for key in set(local_data.keys()) & set(crm_data.keys()):
            local_val = local_data.get(key)
            crm_val = crm_data.get(key)

            # Skip None comparisons
            if local_val is None or crm_val is None:
                continue

            if local_val != crm_val:
                conflicts.append({
                    "field": key,
                    "local_value": local_val,
                    "crm_value": crm_val
                })

        if not conflicts:
            return None

        return {
            "organization_id": organization_id,
            "crm_type": crm_type,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "conflicts": conflicts,
            "local_last_modified": local_last_modified.isoformat() if local_last_modified else None,
            "crm_last_modified": crm_last_modified.isoformat() if crm_last_modified else None,
            "detected_at": datetime.utcnow().isoformat(),
            "strategy": None,  # To be determined by resolver
            "status": "pending"
        }


class ConflictResolver:
    """Resolves conflicts between local and CRM data."""

    def __init__(self, db: AsyncSession, default_strategy: ConflictStrategy = ConflictStrategy.LAST_WRITE_WINS):
        self.db = db
        self.default_strategy = default_strategy
        self.detector = ConflictDetector(db)

    async def resolve_conflict(
        self,
        conflict: Dict[str, Any],
        strategy: Optional[ConflictStrategy] = None
    ) -> Dict[str, Any]:
        """Resolve a conflict using the specified strategy."""
        strategy = strategy or self.default_strategy
        conflict["strategy"] = strategy.value

        if strategy == ConflictStrategy.LAST_WRITE_WINS:
            return await self._resolve_last_write_wins(conflict)
        elif strategy == ConflictStrategy.CRM_WINS:
            return await self._resolve_crm_wins(conflict)
        elif strategy == ConflictStrategy.LOCAL_WINS:
            return await self._resolve_local_wins(conflict)
        elif strategy == ConflictStrategy.MANUAL:
            return await self._queue_for_manual_review(conflict)
        elif strategy == ConflictStrategy.MERGE:
            return await self._resolve_merge(conflict)

        return {"error": "Unknown strategy", "conflict": conflict}

    async def _resolve_last_write_wins(self, conflict: Dict[str, Any]) -> Dict[str, Any]:
        """Resolve conflict by using the most recently modified data."""
        local_modified = conflict.get("local_last_modified")
        crm_modified = conflict.get("crm_last_modified")

        if not local_modified or not crm_modified:
            # If timestamps missing, default to CRM wins
            return await self._resolve_crm_wins(conflict)

        local_time = datetime.fromisoformat(local_modified.replace("Z", "+00:00"))
        crm_time = datetime.fromisoformat(crm_modified.replace("Z", "+00:00"))

        if local_time > crm_time:
            # Local is newer - push to CRM
            conflict["resolution"] = "local_wins"
            conflict["action"] = "push_to_crm"
        else:
            # CRM is newer - pull to local
            conflict["resolution"] = "crm_wins"
            conflict["action"] = "pull_to_local"

        conflict["status"] = "resolved"
        return conflict

    async def _resolve_crm_wins(self, conflict: Dict[str, Any]) -> Dict[str, Any]:
        """Always use CRM data."""
        conflict["resolution"] = "crm_wins"
        conflict["action"] = "pull_to_local"
        conflict["status"] = "resolved"
        return conflict

    async def _resolve_local_wins(self, conflict: Dict[str, Any]) -> Dict[str, Any]:
        """Always use local data."""
        conflict["resolution"] = "local_wins"
        conflict["action"] = "push_to_crm"
        conflict["status"] = "resolved"
        return conflict

    async def _resolve_merge(self, conflict: Dict[str, Any]) -> Dict[str, Any]:
        """Attempt to merge non-conflicting fields."""
        merged_fields = {}
        remaining_conflicts = []

        for field_conflict in conflict.get("conflicts", []):
            field = field_conflict["field"]
            local_val = field_conflict["local_value"]
            crm_val = field_conflict["crm_value"]

            # If one is empty, use the other
            if not local_val and crm_val:
                merged_fields[field] = crm_val
            elif not crm_val and local_val:
                merged_fields[field] = local_val
            else:
                # Both have values - keep as conflict for manual review
                remaining_conflicts.append(field_conflict)

        conflict["merged_fields"] = merged_fields

        if remaining_conflicts:
            conflict["conflicts"] = remaining_conflicts
            conflict["status"] = "partial"
            conflict["resolution"] = "partial_merge"
            # Queue remaining conflicts for manual review
            await self._queue_for_manual_review(conflict)
        else:
            conflict["conflicts"] = []
            conflict["status"] = "resolved"
            conflict["resolution"] = "merged"
            conflict["action"] = "apply_merge"

        return conflict

    async def _queue_for_manual_review(self, conflict: Dict[str, Any]) -> Dict[str, Any]:
        """Queue conflict for manual review."""
        # Store in database for manual review
        from models.crm_sync import CRMConflict  # Assuming this model exists

        # Note: You'd need to create a CRMConflict model
        # For now, log it as a special sync log entry
        log = CRMSyncLog(
            organization_id=conflict["organization_id"],
            entity_type=conflict["entity_type"],
            entity_id=conflict["entity_id"],
            crm_type=conflict["crm_type"],
            operation="conflict",
            status="pending_review",
            error_message=f"Conflict detected: {len(conflict.get('conflicts', []))} fields differ",
            request_data={"conflicts": conflict.get("conflicts", [])},
            response_data={
                "local_last_modified": conflict.get("local_last_modified"),
                "crm_last_modified": conflict.get("crm_last_modified"),
                "strategy": conflict.get("strategy")
            }
        )
        self.db.add(log)
        await self.db.commit()

        conflict["status"] = "pending_review"
        conflict["resolution"] = "manual_review_required"
        conflict["sync_log_id"] = log.id
        return conflict

    async def get_pending_conflicts(
        self,
        organization_id: str,
        crm_type: Optional[str] = None,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Get conflicts pending manual review."""
        query = select(CRMSyncLog).where(
            and_(
                CRMSyncLog.organization_id == organization_id,
                CRMSyncLog.operation == "conflict",
                CRMSyncLog.status == "pending_review"
            )
        )

        if crm_type:
            query = query.where(CRMSyncLog.crm_type == crm_type)

        query = query.order_by(CRMSyncLog.created_at.desc()).limit(limit)

        result = await self.db.execute(query)
        logs = result.scalars().all()

        return [
            {
                "id": log.id,
                "entity_type": log.entity_type,
                "entity_id": log.entity_id,
                "crm_type": log.crm_type,
                "conflicts": log.request_data.get("conflicts", []) if log.request_data else [],
                "local_last_modified": log.response_data.get("local_last_modified") if log.response_data else None,
                "crm_last_modified": log.response_data.get("crm_last_modified") if log.response_data else None,
                "strategy": log.response_data.get("strategy") if log.response_data else None,
                "created_at": log.created_at.isoformat() if log.created_at else None
            }
            for log in logs
        ]

    async def resolve_manual_conflict(
        self,
        conflict_id: str,
        resolution: str,  # "local", "crm", or merged values
        merged_values: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Resolve a conflict manually."""
        # Find the sync log entry
        result = await self.db.execute(
            select(CRMSyncLog).where(CRMSyncLog.id == conflict_id)
        )
        log = result.scalar_one_or_none()

        if not log:
            return {"error": "Conflict not found"}

        if resolution in ["local", "crm"]:
            log.status = "resolved"
            log.response_data = log.response_data or {}
            log.response_data["manual_resolution"] = resolution
            log.response_data["resolved_at"] = datetime.utcnow().isoformat()

            await self.db.commit()

            return {
                "status": "resolved",
                "resolution": resolution,
                "entity_id": log.entity_id,
                "action": "push_to_crm" if resolution == "local" else "pull_to_local"
            }

        elif merged_values:
            # Apply merged values
            # This would update the local entity with merged values
            # and potentially push to CRM
            log.status = "resolved"
            log.response_data = log.response_data or {}
            log.response_data["manual_resolution"] = "merge"
            log.response_data["merged_values"] = merged_values
            log.response_data["resolved_at"] = datetime.utcnow().isoformat()

            await self.db.commit()

            return {
                "status": "resolved",
                "resolution": "merge",
                "entity_id": log.entity_id,
                "merged_values": merged_values
            }

        return {"error": "Invalid resolution"}


class FieldMappingValidator:
    """Validates field mappings between local and CRM fields."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def validate_mapping(
        self,
        organization_id: str,
        crm_type: str,
        field_mappings: Dict[str, str]
    ) -> Dict[str, Any]:
        """Validate field mappings for a CRM connection."""
        # Local fields available
        local_fields = [
            "name", "email", "phone", "company", "title",
            "status", "score", "timeline", "budget",
            "decision_maker", "pain_points", "competitors"
        ]

        errors = []
        warnings = []

        for local_field, crm_field in field_mappings.items():
            # Check local field exists
            if local_field not in local_fields:
                errors.append(f"Unknown local field: {local_field}")
                continue

            # Validate CRM field naming conventions
            if crm_type == "hubspot":
                # HubSpot fields should be lowercase with underscores
                if not crm_field.replace("_", "").isalnum():
                    warnings.append(f"HubSpot field '{crm_field}' may not be valid")
            elif crm_type == "pipedrive":
                # Pipedrive custom fields start with numbers or have specific format
                if crm_field.startswith("cf_"):
                    pass  # Custom field format
            elif crm_type == "salesforce":
                # Salesforce fields end with __c for custom fields
                if not crm_field.endswith("__c") and not crm_field[0].isupper():
                    warnings.append(f"Salesforce field '{crm_field}' should be TitleCase or end with __c")

        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "mapped_fields": len(field_mappings),
            "suggested_mappings": self._suggest_mappings(crm_type)
        }

    def _suggest_mappings(self, crm_type: str) -> Dict[str, str]:
        """Suggest default field mappings for a CRM."""
        if crm_type == "hubspot":
            return {
                "name": "",
                "email": "email",
                "phone": "phone",
                "company": "company",
                "title": "jobtitle",
                "status": "hs_lead_status",
                "score": "ai_lead_score"
            }
        elif crm_type == "pipedrive":
            return {
                "name": "name",
                "email": "email",
                "phone": "phone",
                "company": "org_id",
                "title": "title"
            }
        elif crm_type == "salesforce":
            return {
                "name": "Name",
                "email": "Email",
                "phone": "Phone",
                "company": "Company",
                "title": "Title",
                "status": "Status",
                "score": "Lead_Score__c"
            }
        return {}
