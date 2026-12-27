
from typing import Literal

from pydantic import BaseModel

OrganizationRole = Literal["admin", "operator", "viewer"]


class OrganizationMemberRoleUpdate(BaseModel):
    role: OrganizationRole


class OrganizationMemberReactivate(BaseModel):
    role: OrganizationRole | None = None
