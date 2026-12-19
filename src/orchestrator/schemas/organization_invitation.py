
import uuid
from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
)


class OrganizationInvitationCreate(BaseModel):
    email: EmailStr
    role: Literal["admin", "operator", "viewer"]

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().lower()

        return value


class OrganizationInvitationAccept(BaseModel):
    token: str = Field(min_length=32, max_length=512)


class OrganizationInvitationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    email: EmailStr
    role: Literal["admin", "operator", "viewer"]
    invited_by_user_id: uuid.UUID | None
    accepted_by_user_id: uuid.UUID | None
    status: Literal["pending", "accepted", "revoked", "expired"]
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    expired_at: datetime | None
    created_at: datetime
    updated_at: datetime

class OrganizationInvitationCreatedResponse(OrganizationInvitationResponse):
    token: str