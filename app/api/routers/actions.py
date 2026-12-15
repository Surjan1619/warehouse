from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ROLE_ADMIN, get_current_user
from app.core.db import get_db
from app.models.Alchemy_models import User
from app.repo import undo
from app.schemas.activity import ActionView, UndoRequest

# A worker's own actions and their undo; an administrator may undo anyone's
router = APIRouter()


@router.get("/recent", response_model=List[ActionView])
async def recent_actions(
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """My actions of today, newest first, with their parts and what stops their undo."""
    return await undo.recent(db, current_user.id, current_user.role == ROLE_ADMIN, limit=limit)


@router.get("/{event_id}", response_model=ActionView)
async def get_action(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """One action of the journal; for a part, the action it belongs to."""
    return await undo.action(db, event_id, current_user.id, current_user.role == ROLE_ADMIN)


@router.post("/{event_id}/undo", response_model=ActionView)
async def undo_action(
    event_id: int,
    undo_in: UndoRequest | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Undo an action, one of its parts, or chosen pieces of a receipt (`item_ids`).
    A worker undoes only their own actions of today (403 otherwise); 409 when
    something has changed since (e.g. a piece of the cut was cut again).
    """
    item_ids = undo_in.item_ids if undo_in is not None else None
    return await undo.undo(db, event_id, current_user.id, current_user.role == ROLE_ADMIN, item_ids=item_ids)
