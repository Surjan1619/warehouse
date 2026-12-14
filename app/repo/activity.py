"""
Activity journal: who did what, with what, and when.

Writing an event does not commit. The caller adds the event to the same
transaction as the action it describes, so the two are saved or rolled back
together and the journal never disagrees with the data.
"""
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models.Alchemy_models import ActivityEvent, Product

# Pieces were put into stock
RECEIVE = "receive"
# A piece was cut; quantity and length describe the source piece
CUT = "cut"
# Pieces were consumed
USE = "use"
# Pieces were written off as scrap
SCRAP = "scrap"
# An assembly was finished; details list its cuts and the goods taken out for it
ASSEMBLE = "assemble"
# Piece goods came in (restock or a new product with a quantity); quantity is the number of pieces
PRODUCT_RECEIVE = "product_receive"
# Piece goods were taken out of stock, on their own or for an assembly
PRODUCT_ISSUE = "product_issue"

# A supplier's specification was put into stock; details tell the document and what it brought.
# Each of its rows is journalled too, as `receive` or `product_receive`.
IMPORT = "import"

# A stock item was not found in place while assembling; the item is not changed,
# the entry is for an administrator to check. Details tell the assembly and the code.
MISSING = "missing"

# An administrator cleared the database; details list the groups and the deleted rows
RESET = "reset"

ACTIONS = frozenset({RECEIVE, CUT, USE, SCRAP, ASSEMBLE, PRODUCT_RECEIVE, PRODUCT_ISSUE, IMPORT, MISSING, RESET})

EVENT_LOAD = (
    joinedload(ActivityEvent.user),
    joinedload(ActivityEvent.material),
    joinedload(ActivityEvent.stock_item),
    joinedload(ActivityEvent.product).joinedload(Product.product_type),
)


def add_event(
    db: AsyncSession,
    action: str,
    user_id: int | None,
    *,
    material_id: int | None = None,
    stock_item_id: int | None = None,
    cut_operation_id: int | None = None,
    product_id: int | None = None,
    quantity: int = 1,
    length_mm: int = 0,
    details: dict | None = None,
) -> ActivityEvent:
    """
    Add an event to the session without committing.

    `quantity` is the number of pieces and `length_mm` their total length;
    reports are sums of these two columns.
    """
    if action not in ACTIONS:
        raise ValueError(f"Unknown journal action: {action!r}")
    if quantity < 0 or length_mm < 0:
        raise ValueError("Journal quantity and length cannot be negative")

    event = ActivityEvent(
        action=action,
        user_id=user_id,
        material_id=material_id,
        stock_item_id=stock_item_id,
        cut_operation_id=cut_operation_id,
        product_id=product_id,
        quantity=quantity,
        length_mm=length_mm,
        details=details,
    )
    db.add(event)
    return event


def _filtered(
    query,
    user_id: int | None,
    action: str | None,
    material_id: int | None,
    stock_item_id: int | None,
    date_from: datetime | None,
    date_to: datetime | None,
):
    """Apply the journal filters. `date_from` is inclusive and `date_to` exclusive."""
    if user_id is not None:
        query = query.where(ActivityEvent.user_id == user_id)
    if action is not None:
        query = query.where(ActivityEvent.action == action)
    if material_id is not None:
        query = query.where(ActivityEvent.material_id == material_id)
    if stock_item_id is not None:
        query = query.where(ActivityEvent.stock_item_id == stock_item_id)
    if date_from is not None:
        query = query.where(ActivityEvent.created_at >= date_from)
    if date_to is not None:
        query = query.where(ActivityEvent.created_at < date_to)
    return query


async def list_events(
    db: AsyncSession,
    *,
    user_id: int | None = None,
    action: str | None = None,
    material_id: int | None = None,
    stock_item_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 100,
    offset: int = 0,
):
    """
    Fetch journal entries, newest first.
    `date_from` is inclusive and `date_to` exclusive.
    """
    query = (
        select(ActivityEvent)
        .options(*EVENT_LOAD)
        .order_by(ActivityEvent.created_at.desc(), ActivityEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )
    query = _filtered(query, user_id, action, material_id, stock_item_id, date_from, date_to)
    result = await db.execute(query)
    return result.scalars().all()


async def count_events(
    db: AsyncSession,
    *,
    user_id: int | None = None,
    action: str | None = None,
    material_id: int | None = None,
    stock_item_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> int:
    """Count the journal entries that match the same filters as list_events."""
    query = select(func.count()).select_from(ActivityEvent)
    query = _filtered(query, user_id, action, material_id, stock_item_id, date_from, date_to)
    return await db.scalar(query)
