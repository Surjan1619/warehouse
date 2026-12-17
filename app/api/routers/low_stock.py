from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.repo import low_stock
from app.schemas.stock import LowStockEntry

router = APIRouter()


@router.get("/", response_model=List[LowStockEntry])
async def get_low_stock(db: AsyncSession = Depends(get_db)):
    """
    Materials and products below the minimum the admin set, the shortest of
    them first. A material counts its free pieces in millimetres.
    """
    return await low_stock.low_stock(db)
