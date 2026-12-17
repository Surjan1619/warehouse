from typing import List

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.api.deps import require_admin
from app.repo import low_stock, quick_lengths, stock
from app.schemas.stock import MaterialCreate, MaterialMinimum, MaterialRead, MaterialUpdate, QuickLengths

router = APIRouter()


@router.get("/", response_model=List[MaterialRead])
async def get_materials(db: AsyncSession = Depends(get_db)):
    """Fetch the catalogue of cuttable materials."""
    return await stock.get_all_materials(db)


@router.get("/quick-lengths", response_model=List[QuickLengths])
async def get_quick_lengths(
    kind: Literal["cut", "receive"] = "cut",
    limit: int = Query(quick_lengths.MAX_LENGTHS, ge=1, le=12),
    db: AsyncSession = Depends(get_db),
):
    """
    The lengths of each material used most often lately, for quick buttons:
    `cut` — piece lengths asked for in cuts, `receive` — lengths received.
    Shortest first; materials without any are left out.
    """
    found = await quick_lengths.quick_lengths(db, kind, limit)
    return [QuickLengths(material_id=material_id, lengths_mm=lengths) for material_id, lengths in sorted(found.items())]


@router.post("/", response_model=MaterialRead, status_code=201)
async def add_material(material_in: MaterialCreate, db: AsyncSession = Depends(get_db)):
    """Create a material."""
    return await stock.create_material(db, material_in.model_dump())


@router.patch("/{material_id}", response_model=MaterialRead, dependencies=[Depends(require_admin)])
async def edit_material(material_id: int, material_in: MaterialUpdate, db: AsyncSession = Depends(get_db)):
    """Update the given fields of a material (kerf, shortest useful piece, ...). Admin only."""
    return await stock.update_material(db, material_id, material_in.model_dump(exclude_unset=True))


@router.put("/{material_id}/minimum", response_model=MaterialRead, dependencies=[Depends(require_admin)])
async def set_minimum(material_id: int, minimum: MaterialMinimum, db: AsyncSession = Depends(get_db)):
    """Warn when the free pieces of this material add up to less than this. Admin only."""
    return await low_stock.set_material_minimum(db, material_id, minimum.min_stock_mm)


@router.delete("/{material_id}", dependencies=[Depends(require_admin)])
async def remove_material(material_id: int, db: AsyncSession = Depends(get_db)):
    """Delete a material that no stock item refers to. Admin only."""
    await stock.delete_material(db, material_id)
    return {"message": "Material deleted"}
