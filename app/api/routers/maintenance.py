from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core import rate_limit
from app.core.db import get_db
from app.core.errors import DomainError
from app.models.Alchemy_models import User
from app.repo import maintenance
from app.schemas.maintenance import ClearRequest, ClearResult

# Clearing data is for admins only, and needs their password on top of the token
router = APIRouter(dependencies=[Depends(require_admin)])


@router.post("/clear", response_model=ClearResult)
async def clear(
    clear_in: ClearRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """
    Delete the chosen groups of data in one transaction. Users are kept.
    A wrong password is 403 (not 401, so the admin is not logged out);
    the catalog without the stock, or nothing chosen, is 422.
    After too many wrong passwords the answer is 429 until the pause is over.
    """
    key = str(admin.id)
    wait = rate_limit.clear_by_admin.hit(key)
    if wait:
        raise HTTPException(status_code=429, detail=rate_limit.TOO_MANY, headers={"Retry-After": str(wait)})
    try:
        deleted = await maintenance.clear_database(
            db, admin, clear_in.password, stock=clear_in.stock, journal=clear_in.journal, catalog=clear_in.catalog
        )
    except DomainError as error:
        # Only a wrong password counts; the other refusals come after it was accepted
        if error.status_code != 403:
            rate_limit.clear_by_admin.reset(key)
        raise
    rate_limit.clear_by_admin.reset(key)
    return {"deleted": deleted}
