from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------- auth ----------
class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1, max_length=200)


class UserResponse(BaseModel):
    user_id: int
    username: str
    display_name: str
    role: str
    is_active: bool
    last_login_at: Optional[datetime] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# ---------- services ----------
class ServiceCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=10)
    name_en: str = Field(..., min_length=1, max_length=100)
    name_ar: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    display_order: int = 0
    is_active: bool = True


class ServiceUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=10)
    name_en: Optional[str] = Field(None, min_length=1, max_length=100)
    name_ar: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    display_order: Optional[int] = None
    is_active: Optional[bool] = None


class ServiceResponse(BaseModel):
    service_id: int
    code: str
    name_en: str
    name_ar: Optional[str]
    description: Optional[str]
    display_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ---------- desks ----------
class DeskCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    name_en: str = Field(..., min_length=1, max_length=100)
    name_ar: Optional[str] = Field(None, max_length=100)
    display_order: int = 0
    is_active: bool = True


class DeskUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=20)
    name_en: Optional[str] = Field(None, min_length=1, max_length=100)
    name_ar: Optional[str] = Field(None, max_length=100)
    display_order: Optional[int] = None
    is_active: Optional[bool] = None


class DeskResponse(BaseModel):
    desk_id: int
    code: str
    name_en: str
    name_ar: Optional[str]
    display_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class DeskServiceAssignment(BaseModel):
    service_id: int
    priority: int = 0


class DeskServiceResponse(BaseModel):
    desk_id: int
    service_id: int
    service_code: str
    service_name_en: str
    service_name_ar: Optional[str]
    priority: int


# ---------- users ----------
class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=200)
    display_name: str = Field(..., min_length=1, max_length=100)
    role: str = Field("Operator", pattern="^(Admin|Operator|Display|Viewer)$")
    is_active: bool = True


class UserUpdate(BaseModel):
    display_name: Optional[str] = Field(None, min_length=1, max_length=100)
    role: Optional[str] = Field(None, pattern="^(Admin|Operator|Display|Viewer)$")
    is_active: Optional[bool] = None


class UserPasswordReset(BaseModel):
    new_password: str = Field(..., min_length=6, max_length=200)


# ---------- tickets ----------
class TicketListItem(BaseModel):
    ticket_id: int
    ticket_number: str
    sequence: int
    service_id: int
    service_code: str
    service_name_en: str
    priority: int
    status: str
    issued_at: datetime
    called_at: Optional[datetime]
    served_at: Optional[datetime]
    completed_at: Optional[datetime]
    desk_id: Optional[int]
    desk_code: Optional[str]
    user_id: Optional[int]
    username: Optional[str]
    customer_name: Optional[str]
    customer_phone: Optional[str]
    notes: Optional[str]


class TicketListResponse(BaseModel):
    items: list[TicketListItem]
    total: int
    limit: int
    offset: int


class BulkDeleteRequest(BaseModel):
    ticket_ids: list[int] = Field(..., min_length=1, max_length=1000)


class BulkDeleteResponse(BaseModel):
    deleted: int


# ---------- caller (operator UI) ----------
class CallerDeskInfo(BaseModel):
    desk_id: int
    code: str
    name_en: str
    name_ar: Optional[str]


class CallerTicketInfo(BaseModel):
    ticket_id: int
    ticket_number: str
    service_id: int
    service_code: str
    service_name_en: str
    service_name_ar: Optional[str]
    priority: int
    status: str
    issued_at: datetime
    called_at: Optional[datetime]
    customer_name: Optional[str]
    customer_phone: Optional[str]


class CallerState(BaseModel):
    desk: Optional[CallerDeskInfo]
    current_ticket: Optional[CallerTicketInfo]
    queue_size: int
    queue: list[CallerTicketInfo]


class StartSessionRequest(BaseModel):
    desk_id: int


# ---------- settings ----------
class SettingResponse(BaseModel):
    key: str
    value: str
    description: Optional[str]
    updated_at: datetime


class SettingUpsert(BaseModel):
    value: str
    description: Optional[str] = None
