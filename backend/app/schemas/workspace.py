from typing import Any, Dict, List, Optional
from datetime import datetime
from pydantic import BaseModel, ConfigDict
from app.models.workspace import WorkspaceRole, WorkspaceTemplateType

# Workspace Member Schemas
class WorkspaceMemberBase(BaseModel):
    user_id: int
    role: WorkspaceRole

class WorkspaceMemberCreate(WorkspaceMemberBase):
    pass

class WorkspaceMemberUpdate(BaseModel):
    role: WorkspaceRole

class WorkspaceMemberResponse(WorkspaceMemberBase):
    id: int
    workspace_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    email: Optional[str] = None # Helper for UI

    model_config = ConfigDict(from_attributes=True)

# Workspace Template Schemas
class WorkspaceTemplateBase(BaseModel):
    name: str
    template_type: WorkspaceTemplateType
    content: dict

class WorkspaceTemplateCreate(WorkspaceTemplateBase):
    pass

class WorkspaceTemplateUpdate(BaseModel):
    name: Optional[str] = None
    content: Optional[dict] = None

class WorkspaceTemplateResponse(WorkspaceTemplateBase):
    id: int
    workspace_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class WorkspaceTemplateAssignmentBase(BaseModel):
    template_id: int
    project_key: Optional[str] = None
    issue_type_id: Optional[str] = None
    workflow: Optional[str] = None
    is_default: bool = False


class WorkspaceTemplateAssignmentCreate(WorkspaceTemplateAssignmentBase):
    pass


class WorkspaceTemplateAssignmentUpdate(BaseModel):
    template_id: Optional[int] = None
    project_key: Optional[str] = None
    issue_type_id: Optional[str] = None
    workflow: Optional[str] = None
    is_default: Optional[bool] = None


class WorkspaceTemplateAssignmentResponse(WorkspaceTemplateAssignmentBase):
    id: int
    workspace_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    template: Optional[WorkspaceTemplateResponse] = None

    model_config = ConfigDict(from_attributes=True)

# Workspace Schemas
class WorkspaceBase(BaseModel):
    name: str

class WorkspaceCreate(WorkspaceBase):
    pass

class WorkspaceUpdate(WorkspaceBase):
    pass

class WorkspaceResponse(WorkspaceBase):
    id: int
    owner_id: int
    role: Optional[WorkspaceRole] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    model_config = ConfigDict(from_attributes=True)

class WorkspaceDetailResponse(WorkspaceResponse):
    members: List[WorkspaceMemberResponse]
    templates: List[WorkspaceTemplateResponse]
    template_assignments: List[WorkspaceTemplateAssignmentResponse] = []


class WorkspaceAuditLogResponse(BaseModel):
    id: int
    user_id: Optional[int] = None
    action: str
    metadata: Dict[str, Any] = {}
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkspaceUsageResponse(BaseModel):
    workspace_id: int
    members_count: int
    templates_count: int
    shared_connections_count: int
    jobs_count: int
    audit_events_count: int
    plan: str = "free"
    ai_usage_this_month: int = 0
    free_tier_limit: int = 5
    free_tier_remaining: int | None = None
