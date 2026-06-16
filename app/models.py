from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Boolean, Enum, UniqueConstraint, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum

from app.database import Base


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class IncidentStatus(str, enum.Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


class IncidentSeverity(str, enum.Enum):
    SEV1 = "sev1"
    SEV2 = "sev2"
    SEV3 = "sev3"
    SEV4 = "sev4"


class ActionItemStatus(str, enum.Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    OVERDUE = "overdue"
    EXTENSION_REQUESTED = "extension_requested"
    EXTENSION_APPROVED = "extension_approved"
    EXTENSION_REJECTED = "extension_rejected"
    ESCALATED = "escalated"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    email = Column(String(100), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(100))
    role = Column(Enum(UserRole), default=UserRole.VIEWER, nullable=False)
    is_active = Column(Boolean, default=True)
    is_default_password = Column(Boolean, default=False)
    last_login_at = Column(DateTime(timezone=True))
    last_password_change_at = Column(DateTime(timezone=True))

    incidents_created = relationship("Incident", foreign_keys="Incident.creator_id", back_populates="creator")
    action_items_assigned = relationship("ActionItem", foreign_keys="ActionItem.assignee_id", back_populates="assignee")
    reminders = relationship("Reminder", foreign_keys="Reminder.user_id", back_populates="user")
    refresh_tokens = relationship("RefreshToken", foreign_keys="RefreshToken.user_id", back_populates="user", cascade="all, delete-orphan")
    action_items_approved = relationship("ActionItem", foreign_keys="ActionItem.extension_approver_id", back_populates="extension_approver")

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token = Column(String(512), unique=True, index=True, nullable=False)
    device_id = Column(String(128), index=True)
    device_name = Column(String(200))
    expires_at = Column(DateTime(timezone=True), nullable=False)
    is_revoked = Column(Boolean, default=False)
    revoked_at = Column(DateTime(timezone=True))
    revoked_by = Column(Integer, ForeignKey("users.id"))
    last_used_at = Column(DateTime(timezone=True))
    client_ip = Column(String(100))
    user_agent = Column(String(500))

    user = relationship("User", foreign_keys=[user_id], back_populates="refresh_tokens")
    revoker = relationship("User", foreign_keys=[revoked_by])

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text)
    status = Column(Enum(IncidentStatus), default=IncidentStatus.OPEN, nullable=False)
    severity = Column(Enum(IncidentSeverity), default=IncidentSeverity.SEV3, nullable=False)
    responsible_team = Column(String(100), nullable=False)
    impact_scope = Column(Text)
    root_cause = Column(Text)
    summary = Column(Text)
    lessons_learned = Column(Text)

    alert_triggered_at = Column(DateTime(timezone=True))
    acknowledged_at = Column(DateTime(timezone=True))
    started_at = Column(DateTime(timezone=True))
    resolved_at = Column(DateTime(timezone=True))
    closed_at = Column(DateTime(timezone=True))
    timezone = Column(String(50), default="Asia/Shanghai")

    creator_id = Column(Integer, ForeignKey("users.id"))
    creator = relationship("User", foreign_keys=[creator_id], back_populates="incidents_created")

    timelines = relationship("Timeline", back_populates="incident", cascade="all, delete-orphan", order_by="Timeline.occurred_at")
    action_items = relationship("ActionItem", back_populates="incident", cascade="all, delete-orphan")
    reminders = relationship("Reminder", back_populates="incident", cascade="all, delete-orphan")
    tags = relationship("IncidentTag", back_populates="incident", cascade="all, delete-orphan")
    related_incidents = relationship(
        "IncidentRelation",
        foreign_keys="IncidentRelation.incident_id",
        back_populates="incident",
        cascade="all, delete-orphan"
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class Timeline(Base):
    __tablename__ = "timelines"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    event_type = Column(String(100), nullable=False)
    description = Column(Text, nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"))

    incident = relationship("Incident", back_populates="timelines")
    creator = relationship("User", foreign_keys=[created_by])

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ActionItem(Base):
    __tablename__ = "action_items"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text)
    status = Column(Enum(ActionItemStatus), default=ActionItemStatus.PENDING, nullable=False)
    priority = Column(Integer, default=3)
    due_date = Column(DateTime(timezone=True))
    assignee_id = Column(Integer, ForeignKey("users.id"))
    original_due_date = Column(DateTime(timezone=True))
    extension_due_date = Column(DateTime(timezone=True))
    extension_reason = Column(Text)
    extension_approver_id = Column(Integer, ForeignKey("users.id"))
    extension_approved_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    completed_evidence = Column(Text)
    review_notes = Column(Text)
    reviewed_by = Column(Integer, ForeignKey("users.id"))
    reviewed_at = Column(DateTime(timezone=True))
    is_overdue_notified = Column(Boolean, default=False)
    overdue_count = Column(Integer, default=0)
    escalation_level = Column(Integer, default=0)
    escalated_at = Column(DateTime(timezone=True))
    escalated_by = Column(Integer, ForeignKey("users.id"))
    escalated_to_id = Column(Integer, ForeignKey("users.id"))

    incident = relationship("Incident", back_populates="action_items")
    assignee = relationship("User", foreign_keys=[assignee_id], back_populates="action_items_assigned")
    extension_approver = relationship("User", foreign_keys=[extension_approver_id], back_populates="action_items_approved")
    history_logs = relationship("ActionItemHistory", back_populates="action_item", cascade="all, delete-orphan")

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class ActionItemHistory(Base):
    __tablename__ = "action_item_history"

    id = Column(Integer, primary_key=True, index=True)
    action_item_id = Column(Integer, ForeignKey("action_items.id"), nullable=False)
    action_type = Column(String(50), nullable=False)
    old_value = Column(Text)
    new_value = Column(Text)
    changed_by = Column(Integer, ForeignKey("users.id"))

    action_item = relationship("ActionItem", back_populates="history_logs")
    changer = relationship("User", foreign_keys=[changed_by])

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Reminder(Base):
    __tablename__ = "reminders"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    message = Column(Text, nullable=False)
    reminder_type = Column(String(50), nullable=False)
    is_sent = Column(Boolean, default=False)
    scheduled_at = Column(DateTime(timezone=True), nullable=False)
    sent_at = Column(DateTime(timezone=True))
    retry_count = Column(Integer, default=0)
    backoff_seconds = Column(Integer, default=3600)
    related_entity_id = Column(Integer)
    related_entity_type = Column(String(50))
    acknowledged = Column(Boolean, default=False)
    acknowledged_at = Column(DateTime(timezone=True))
    acknowledged_by = Column(Integer, ForeignKey("users.id"))
    response_time_seconds = Column(Integer)
    adaptive_factor = Column(Integer, default=1)

    incident = relationship("Incident", back_populates="reminders")
    user = relationship("User", foreign_keys=[user_id], back_populates="reminders")
    acknowledger = relationship("User", foreign_keys=[acknowledged_by])

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class IncidentTemplate(Base):
    __tablename__ = "incident_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text)
    template_type = Column(String(50), nullable=False)
    content = Column(Text, nullable=False)
    is_default = Column(Boolean, default=False)
    created_by = Column(Integer, ForeignKey("users.id"))

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class IncidentTag(Base):
    __tablename__ = "incident_tags"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    tag = Column(String(50), nullable=False)

    incident = relationship("Incident", back_populates="tags")

    __table_args__ = (
        UniqueConstraint('incident_id', 'tag', name='unique_incident_tag'),
    )


class IncidentRelation(Base):
    __tablename__ = "incident_relations"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    related_incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    relation_type = Column(String(50), default="similar")

    incident = relationship("Incident", foreign_keys=[incident_id], back_populates="related_incidents")
    related_incident = relationship("Incident", foreign_keys=[related_incident_id])

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    action = Column(String(100), nullable=False)
    target_type = Column(String(50))
    target_id = Column(Integer)
    detail = Column(Text)
    client_ip = Column(String(100))
    user_agent = Column(String(500))
    success = Column(Boolean, default=True)

    actor = relationship("User", foreign_keys=[actor_id])

    created_at = Column(DateTime(timezone=True), server_default=func.now())
