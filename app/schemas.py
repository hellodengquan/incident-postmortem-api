from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


class UserRole(str, Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class IncidentStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


class IncidentSeverity(str, Enum):
    SEV1 = "sev1"
    SEV2 = "sev2"
    SEV3 = "sev3"
    SEV4 = "sev4"


class ActionItemStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    OVERDUE = "overdue"
    EXTENSION_REQUESTED = "extension_requested"
    EXTENSION_APPROVED = "extension_approved"
    EXTENSION_REJECTED = "extension_rejected"
    ESCALATED = "escalated"


class UserBase(BaseModel):
    username: str
    email: EmailStr
    full_name: Optional[str] = None
    role: UserRole = UserRole.VIEWER


class UserCreate(UserBase):
    password: str


class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    full_name: Optional[str] = None
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class UserResponse(UserBase):
    id: int
    is_active: bool
    is_default_password: bool = False
    last_login_at: Optional[datetime] = None
    last_password_change_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class Token(BaseModel):
    access_token: str
    token_type: str
    refresh_token: Optional[str] = None
    expires_in: Optional[int] = None
    must_change_password: bool = False


class LoginResponse(Token):
    user: UserResponse
    device_id: Optional[str] = None
    device_name: Optional[str] = None


class TokenData(BaseModel):
    username: Optional[str] = None
    token_type: Optional[str] = "access"


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class TimelineBase(BaseModel):
    event_type: str
    description: str
    occurred_at: datetime


class TimelineCreate(TimelineBase):
    pass


class TimelineUpdate(BaseModel):
    event_type: Optional[str] = None
    description: Optional[str] = None
    occurred_at: Optional[datetime] = None


class TimelineResponse(TimelineBase):
    id: int
    incident_id: int
    created_by: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ActionItemHistoryResponse(BaseModel):
    id: int
    action_item_id: int
    action_type: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    changed_by: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ActionItemBase(BaseModel):
    title: str
    description: Optional[str] = None
    status: ActionItemStatus = ActionItemStatus.PENDING
    priority: int = 3
    due_date: Optional[datetime] = None
    assignee_id: Optional[int] = None


class ActionItemCreate(ActionItemBase):
    pass


class ActionItemUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[ActionItemStatus] = None
    priority: Optional[int] = None
    due_date: Optional[datetime] = None
    assignee_id: Optional[int] = None
    completed_evidence: Optional[str] = None


class ExtensionRequest(BaseModel):
    extension_due_date: datetime
    extension_reason: str


class ExtensionReview(BaseModel):
    approved: bool
    review_notes: Optional[str] = None


class ActionItemReview(BaseModel):
    review_notes: Optional[str] = None
    approved: bool = True


class EscalationRequest(BaseModel):
    reason: str
    escalate_to_id: Optional[int] = None


class ActionItemResponse(ActionItemBase):
    id: int
    incident_id: int
    original_due_date: Optional[datetime] = None
    extension_due_date: Optional[datetime] = None
    extension_reason: Optional[str] = None
    extension_approver_id: Optional[int] = None
    extension_approved_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    completed_evidence: Optional[str] = None
    review_notes: Optional[str] = None
    reviewed_by: Optional[int] = None
    reviewed_at: Optional[datetime] = None
    is_overdue_notified: bool = False
    overdue_count: int = 0
    escalation_level: int = 0
    escalated_at: Optional[datetime] = None
    escalated_by: Optional[int] = None
    escalated_to_id: Optional[int] = None
    history_logs: List[ActionItemHistoryResponse] = []
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ReminderBase(BaseModel):
    user_id: int
    message: str
    reminder_type: str
    scheduled_at: datetime
    incident_id: int
    related_entity_id: Optional[int] = None
    related_entity_type: Optional[str] = None


class ReminderCreate(ReminderBase):
    pass


class ReminderResponse(ReminderBase):
    id: int
    incident_id: int
    is_sent: bool
    sent_at: Optional[datetime] = None
    retry_count: int = 0
    backoff_seconds: int = 3600
    acknowledged: bool = False
    acknowledged_at: Optional[datetime] = None
    acknowledged_by: Optional[int] = None
    response_time_seconds: Optional[int] = None
    adaptive_factor: float = 1.0
    created_at: datetime

    class Config:
        from_attributes = True


class ReminderAcknowledge(BaseModel):
    pass


class IncidentTagResponse(BaseModel):
    id: int
    incident_id: int
    tag: str

    class Config:
        from_attributes = True


class IncidentRelationBase(BaseModel):
    related_incident_id: int
    relation_type: str = "similar"


class IncidentRelationCreate(IncidentRelationBase):
    pass


class IncidentRelationResponse(IncidentRelationBase):
    id: int
    incident_id: int
    created_at: datetime

    class Config:
        from_attributes = True


class IncidentBase(BaseModel):
    title: str
    description: Optional[str] = None
    status: IncidentStatus = IncidentStatus.OPEN
    severity: IncidentSeverity = IncidentSeverity.SEV3
    responsible_team: str
    impact_scope: Optional[str] = None
    root_cause: Optional[str] = None
    summary: Optional[str] = None
    lessons_learned: Optional[str] = None
    alert_triggered_at: Optional[datetime] = None
    acknowledged_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    timezone: Optional[str] = "Asia/Shanghai"


class IncidentCreate(IncidentBase):
    tags: Optional[List[str]] = None


class IncidentUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[IncidentStatus] = None
    severity: Optional[IncidentSeverity] = None
    responsible_team: Optional[str] = None
    impact_scope: Optional[str] = None
    root_cause: Optional[str] = None
    summary: Optional[str] = None
    lessons_learned: Optional[str] = None
    alert_triggered_at: Optional[datetime] = None
    acknowledged_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    timezone: Optional[str] = None


class IncidentResponse(IncidentBase):
    id: int
    creator_id: Optional[int] = None
    creator: Optional[UserResponse] = None
    timelines: List[TimelineResponse] = []
    action_items: List[ActionItemResponse] = []
    tags: List[IncidentTagResponse] = []
    related_incidents: List[IncidentRelationResponse] = []
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class IncidentListResponse(BaseModel):
    items: List[IncidentResponse]
    total: int
    page: int
    page_size: int


class TemplateBase(BaseModel):
    name: str
    description: Optional[str] = None
    template_type: str
    content: str
    is_default: bool = False


class TemplateCreate(TemplateBase):
    pass


class TemplateUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    template_type: Optional[str] = None
    content: Optional[str] = None
    is_default: Optional[bool] = None


class TemplateResponse(TemplateBase):
    id: int
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class SimilarityDetail(BaseModel):
    tag_score: float
    team_score: float
    severity_score: float
    semantic_score: float
    semantic_enabled: bool


class SimilarIncidentResult(BaseModel):
    incident: IncidentResponse
    similarity_score: float
    common_tags: List[str]
    detail: Optional[SimilarityDetail] = None


class AuditLogResponse(BaseModel):
    id: int
    actor_id: int
    actor_username: Optional[str] = None
    action: str
    target_type: Optional[str] = None
    target_id: Optional[int] = None
    detail: Optional[str] = None
    client_ip: Optional[str] = None
    user_agent: Optional[str] = None
    success: bool
    created_at: datetime

    class Config:
        from_attributes = True


class AuditLogListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[AuditLogResponse]
