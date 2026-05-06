#!/usr/bin/env python3
"""
Skill models for the skill-based architecture

Tracks:
- Loaded skill configurations
- Skill execution history
- Persistent skill state across calls
"""
import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Integer, Boolean, Text, ForeignKey, JSON, Index
from sqlalchemy.orm import relationship

from models.base import BaseModel


class Skill(BaseModel):
    """Loaded skill configuration and metadata.

    This represents a skill that has been loaded into the system,
    either from a .skill.md file or from a built-in skill class.
    """
    __tablename__ = "skills"

    # Skill identification
    name = Column(String(100), nullable=False, index=True)
    version = Column(String(20), nullable=False)
    description = Column(Text)
    author = Column(String(255))

    # Source tracking
    source_type = Column(String(20), default="file")  # file, builtin, database
    source_path = Column(String(500))  # Path to .skill.md file or module path
    file_hash = Column(String(64))  # SHA-256 hash of skill file for change detection

    # Configuration
    dependencies = Column(JSON, default=list)  # List of skill names this skill depends on
    triggers = Column(JSON, default=list)  # Events that trigger this skill
    requires_state = Column(JSON, default=list)  # Required state fields
    produces_state = Column(JSON, default=list)  # State fields this skill produces
    permissions = Column(JSON, default=list)  # Required permissions
    config = Column(JSON, default=dict)  # Skill-specific configuration

    # Status
    is_active = Column(Boolean, default=True)
    is_loaded = Column(Boolean, default=True)  # Currently loaded in engine
    load_order = Column(Integer, default=0)  # Order in which skill was loaded
    load_error = Column(Text)  # Error message if skill failed to load

    # Statistics
    execution_count = Column(Integer, default=0)
    success_count = Column(Integer, default=0)
    error_count = Column(Integer, default=0)
    last_executed_at = Column(DateTime)
    last_error_at = Column(DateTime)
    last_error_message = Column(Text)

    # Relationships
    organization = relationship("Organization", back_populates="skills")
    executions = relationship("SkillExecution", back_populates="skill", lazy="dynamic")
    states = relationship("SkillState", back_populates="skill", lazy="dynamic")

    # Indexes for common queries
    __table_args__ = (
        Index('ix_skills_name_org', 'name', 'organization_id', unique=True),
        Index('ix_skills_active', 'is_active', 'is_loaded'),
    )

    def record_execution(self, success: bool, error_message: str = None):
        """Record an execution attempt."""
        self.execution_count += 1
        self.last_executed_at = datetime.utcnow()

        if success:
            self.success_count += 1
        else:
            self.error_count += 1
            self.last_error_at = datetime.utcnow()
            self.last_error_message = error_message

    def calculate_success_rate(self) -> float:
        """Calculate success rate as percentage."""
        if self.execution_count == 0:
            return 100.0
        return (self.success_count / self.execution_count) * 100

    def to_dict(self, include_stats: bool = True):
        data = {
            "id": self.id,
            "organization_id": self.organization_id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "source_type": self.source_type,
            "source_path": self.source_path,
            "dependencies": self.dependencies,
            "triggers": self.triggers,
            "requires_state": self.requires_state,
            "produces_state": self.produces_state,
            "permissions": self.permissions,
            "config": self.config,
            "is_active": self.is_active,
            "is_loaded": self.is_loaded,
            "load_order": self.load_order,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

        if include_stats:
            data["stats"] = {
                "execution_count": self.execution_count,
                "success_count": self.success_count,
                "error_count": self.error_count,
                "success_rate": self.calculate_success_rate(),
                "last_executed_at": self.last_executed_at.isoformat() if self.last_executed_at else None,
                "last_error_at": self.last_error_at.isoformat() if self.last_error_at else None,
                "last_error_message": self.last_error_message,
            }

        return data


class SkillExecution(BaseModel):
    """Record of a skill execution.

    Tracks when skills were invoked, their inputs/outputs, and results.
    Useful for debugging, auditing, and analytics.
    """
    __tablename__ = "skill_executions"

    # Relations
    skill_id = Column(String(36), ForeignKey("skills.id"), nullable=False)
    call_id = Column(String(36), ForeignKey("calls.id"))  # Optional: associated call
    lead_id = Column(String(36), ForeignKey("leads.id"))  # Optional: associated lead
    campaign_id = Column(String(36), ForeignKey("campaigns.id"))  # Optional: associated campaign
    user_id = Column(String(36), ForeignKey("users.id"))  # Optional: user who triggered it

    # Execution context
    execution_type = Column(String(20), default="automatic")  # automatic, manual, api, scheduled
    trigger_event = Column(String(50))  # Event that triggered execution (e.g., "call.started")

    # Execution details
    tool_name = Column(String(100))  # Specific tool that was executed (if applicable)
    input_data = Column(JSON, default=dict)  # Input parameters
    output_data = Column(JSON, default=dict)  # Output/result data
    state_snapshot = Column(JSON, default=dict)  # Skill state at time of execution

    # Timing
    started_at = Column(DateTime, nullable=False)
    completed_at = Column(DateTime)
    duration_ms = Column(Integer)  # Execution duration in milliseconds

    # Result
    status = Column(String(20), default="running")  # running, completed, failed, cancelled
    error_code = Column(String(50))
    error_message = Column(Text)
    stack_trace = Column(Text)

    # Performance metrics
    tokens_used = Column(Integer)  # AI tokens if applicable
    cost_cents = Column(Integer, default=0)  # Cost of execution

    # Relationships
    skill = relationship("Skill", back_populates="executions")
    call = relationship("Call", foreign_keys=[call_id])
    lead = relationship("Lead", foreign_keys=[lead_id])

    # Indexes for common queries
    __table_args__ = (
        Index('ix_skill_execs_skill_time', 'skill_id', 'started_at'),
        Index('ix_skill_execs_call', 'call_id', 'started_at'),
        Index('ix_skill_execs_status', 'status', 'started_at'),
        Index('ix_skill_execs_org_time', 'organization_id', 'started_at'),
    )

    def complete(self, output_data: dict = None, duration_ms: int = None):
        """Mark execution as completed."""
        self.status = "completed"
        self.completed_at = datetime.utcnow()
        if output_data:
            self.output_data = output_data
        if duration_ms:
            self.duration_ms = duration_ms
        else:
            self.duration_ms = int((self.completed_at - self.started_at).total_seconds() * 1000)

    def fail(self, error_code: str, error_message: str, stack_trace: str = None):
        """Mark execution as failed."""
        self.status = "failed"
        self.completed_at = datetime.utcnow()
        self.error_code = error_code
        self.error_message = error_message
        self.stack_trace = stack_trace
        self.duration_ms = int((self.completed_at - self.started_at).total_seconds() * 1000)

    def to_dict(self, include_input: bool = True, include_output: bool = True):
        data = {
            "id": self.id,
            "organization_id": self.organization_id,
            "skill_id": self.skill_id,
            "skill_name": self.skill.name if self.skill else None,
            "call_id": self.call_id,
            "lead_id": self.lead_id,
            "campaign_id": self.campaign_id,
            "user_id": self.user_id,
            "execution_type": self.execution_type,
            "trigger_event": self.trigger_event,
            "tool_name": self.tool_name,
            "status": self.status,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "duration_ms": self.duration_ms,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "tokens_used": self.tokens_used,
            "cost_cents": self.cost_cents,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

        if include_input:
            data["input_data"] = self.input_data
            data["state_snapshot"] = self.state_snapshot

        if include_output:
            data["output_data"] = self.output_data

        if self.status == "failed":
            data["stack_trace"] = self.stack_trace

        return data


class SkillState(BaseModel):
    """Persistent skill state storage.

    Allows skills to maintain state across calls and sessions.
    Each state record is scoped to a specific skill and context (e.g., lead, call, campaign).
    """
    __tablename__ = "skill_states"

    # Relations
    skill_id = Column(String(36), ForeignKey("skills.id"), nullable=False)
    call_id = Column(String(36), ForeignKey("calls.id"))  # Optional: call-scoped state
    lead_id = Column(String(36), ForeignKey("leads.id"))  # Optional: lead-scoped state
    campaign_id = Column(String(36), ForeignKey("campaigns.id"))  # Optional: campaign-scoped state
    user_id = Column(String(36), ForeignKey("users.id"))  # Optional: user-scoped state

    # State identification
    state_key = Column(String(100), default="default")  # Key for multiple states per scope
    execution_id = Column(String(36))  # Optional: link to specific execution

    # State data
    state_data = Column(JSON, default=dict)  # The actual state data
    state_schema_version = Column(String(20), default="1.0.0")  # For migrations

    # State metadata
    context_type = Column(String(20))  # global, call, lead, campaign, user
    priority = Column(Integer, default=0)  # For ordering/merging states

    # Lifecycle
    is_active = Column(Boolean, default=True)  # Whether this state is currently active
    expires_at = Column(DateTime)  # Optional: state expiration
    last_accessed_at = Column(DateTime)
    access_count = Column(Integer, default=0)

    # Relationships
    skill = relationship("Skill", back_populates="states")
    call = relationship("Call", foreign_keys=[call_id])
    lead = relationship("Lead", foreign_keys=[lead_id])

    # Indexes for common queries
    __table_args__ = (
        Index('ix_skill_states_lookup', 'skill_id', 'context_type', 'state_key'),
        Index('ix_skill_states_call', 'call_id', 'skill_id'),
        Index('ix_skill_states_lead', 'lead_id', 'skill_id'),
        Index('ix_skill_states_active', 'is_active', 'expires_at'),
    )

    def access(self):
        """Record an access to this state."""
        self.last_accessed_at = datetime.utcnow()
        self.access_count += 1

    def update_state(self, new_data: dict, merge: bool = True):
        """Update state data.

        Args:
            new_data: New state data to store
            merge: If True, merge with existing data. If False, replace.
        """
        if merge and self.state_data:
            self.state_data = {**self.state_data, **new_data}
        else:
            self.state_data = new_data
        self.access()

    def get_value(self, key: str, default=None):
        """Get a specific value from state."""
        self.access()
        return self.state_data.get(key, default)

    def set_value(self, key: str, value):
        """Set a specific value in state."""
        if not self.state_data:
            self.state_data = {}
        self.state_data[key] = value
        self.access()

    def is_expired(self) -> bool:
        """Check if state has expired."""
        if not self.expires_at:
            return False
        return datetime.utcnow() > self.expires_at

    def to_dict(self, include_data: bool = True):
        data = {
            "id": self.id,
            "organization_id": self.organization_id,
            "skill_id": self.skill_id,
            "skill_name": self.skill.name if self.skill else None,
            "call_id": self.call_id,
            "lead_id": self.lead_id,
            "campaign_id": self.campaign_id,
            "user_id": self.user_id,
            "state_key": self.state_key,
            "execution_id": self.execution_id,
            "context_type": self.context_type,
            "priority": self.priority,
            "is_active": self.is_active,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "last_accessed_at": self.last_accessed_at.isoformat() if self.last_accessed_at else None,
            "access_count": self.access_count,
            "state_schema_version": self.state_schema_version,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

        if include_data:
            data["state_data"] = self.state_data

        return data


class SkillVersionHistory(BaseModel):
    """History of skill versions for rollback and audit.

    Stores previous versions of skill configurations when they are updated.
    """
    __tablename__ = "skill_version_history"

    # Relations
    skill_id = Column(String(36), ForeignKey("skills.id"), nullable=False)

    # Version info
    version = Column(String(20), nullable=False)
    previous_version = Column(String(20))

    # Stored configuration
    config = Column(JSON, default=dict)
    prompt_template = Column(Text)
    file_content = Column(Text)  # Full file content if applicable
    file_hash = Column(String(64))

    # Change metadata
    change_type = Column(String(20))  # created, updated, reloaded, rolled_back
    change_reason = Column(Text)
    changed_by = Column(String(36), ForeignKey("users.id"))
    change_metadata = Column(JSON, default=dict)

    # Rollback info
    is_current = Column(Boolean, default=True)
    rolled_back_at = Column(DateTime)
    rolled_back_by = Column(String(36), ForeignKey("users.id"))

    # Indexes
    __table_args__ = (
        Index('ix_skill_versions_skill', 'skill_id', 'created_at'),
        Index('ix_skill_versions_current', 'skill_id', 'is_current'),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "skill_id": self.skill_id,
            "version": self.version,
            "previous_version": self.previous_version,
            "change_type": self.change_type,
            "change_reason": self.change_reason,
            "changed_by": self.changed_by,
            "is_current": self.is_current,
            "rolled_back_at": self.rolled_back_at.isoformat() if self.rolled_back_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
