from typing import Literal

from pydantic import BaseModel, Field


class GateRequest(BaseModel):
    template: str = "roller_garage"
    width_mm: int = Field(..., gt=0, le=20000)
    height_mm: int = Field(..., gt=0, le=20000)
    # The calculator's box size ("chaps"), in centimetres
    box_cm: Literal[30, 35, 40] = 30
    # Height of one slat; 77 for the AG/77 and PD/77 profiles
    slat_height_mm: int = Field(77, ge=20, le=200)
    opening: Literal["motor", "manual"] = "motor"
    colour: str | None = Field(None, max_length=30)
    # The worker's pick per line: role -> material or product id
    choices: dict[str, int] = Field(default_factory=dict, max_length=50)


class GateCandidate(BaseModel):
    id: int
    name: str
    colour: str | None = None
    # For goods: the unit and how many are in stock
    unit: str | None = None
    available: int | None = None


class GateLine(BaseModel):
    role: str
    title: str
    kind: Literal["material", "product"]
    # Materials are cut to this length; goods have none
    length_mm: int | None = None
    quantity: int
    chosen_id: int | None = None
    candidates: list[GateCandidate]
    # "not_in_catalogue": nothing in the catalogue matches; "other_colour": not of the asked colour
    note: Literal["not_in_catalogue", "other_colour"] | None = None


class GateBill(BaseModel):
    template: str
    title: str
    slats: int
    lines: list[GateLine]
    colours: list[str]


class GateTemplate(BaseModel):
    key: str
    title: str
