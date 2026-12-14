from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, field_serializer

# Surrounding spaces are dropped; a required field of only spaces is refused
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
# Any spelling: spaces, dashes, +374 are fine, only the digits are kept
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]

# "person": a private client, "company": a company
Kind = Literal["person", "company"]


class CustomerCreate(BaseModel):
    kind: Kind = "person"
    name: Name
    phone: Phone
    address: Address
    note: Note | None = None


class CustomerUpdate(BaseModel):
    """Only the fields that are sent change."""
    kind: Kind | None = None
    name: Name | None = None
    phone: Phone | None = None
    address: Address | None = None
    note: Note | None = None


class CustomerRead(BaseModel):
    id: int
    kind: Kind
    name: str
    phone: str
    address: str
    note: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("created_at")
    def created_at_as_utc(self, value: datetime) -> str:
        # The database keeps UTC without an offset; state it for the browser
        return value.replace(tzinfo=timezone.utc).isoformat()


class CustomerBrief(BaseModel):
    """The customer shown with an assembly."""
    id: int
    kind: Kind
    name: str
    phone: str
    address: str

    model_config = ConfigDict(from_attributes=True)
