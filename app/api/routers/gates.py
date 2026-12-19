from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.repo import gates
from app.schemas.gate import GateBill, GateRequest, GateTemplate

router = APIRouter()


@router.get("/templates", response_model=List[GateTemplate])
async def templates():
    """The kinds of gates the program can work out."""
    return [GateTemplate(key=key, title=title) for key, title in gates.TEMPLATES.items()]


@router.post("/bill", response_model=GateBill)
async def bill(gate_in: GateRequest, db: AsyncSession = Depends(get_db)):
    """
    What a gate of this size is made of: profiles to cut (with lengths) and
    goods to take, each matched to the catalogue. Nothing is changed; the
    assembly itself is planned and saved through /assemblies.
    """
    gate = gates.Gate(
        width_mm=gate_in.width_mm,
        height_mm=gate_in.height_mm,
        box_cm=gate_in.box_cm,
        slat_height_mm=gate_in.slat_height_mm,
        opening=gate_in.opening,
    )
    return await gates.bill_of_materials(db, gate_in.template, gate, gate_in.colour, gate_in.choices)
