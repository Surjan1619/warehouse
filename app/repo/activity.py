"""
Activity journal: who did what, with what, and when.

Writing an event does not commit. The caller adds the event to the same
transaction as the action it describes, so the two are saved or rolled back
together and the journal never disagrees with the data.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.config import settings
from app.models.Alchemy_models import ActivityEvent, CutOperation, DocumentImport, Product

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

# An action was undone (app/repo/undo.py). The undone entry gets `undone_at`;
# details tell its id and action, and for a receipt the pieces taken back.
# Quantity and length repeat what was undone.
UNDO = "undo"

ACTIONS = frozenset({RECEIVE, CUT, USE, SCRAP, ASSEMBLE, PRODUCT_RECEIVE, PRODUCT_ISSUE, IMPORT, MISSING, RESET, UNDO})

EVENT_LOAD = (
    joinedload(ActivityEvent.user),
    joinedload(ActivityEvent.undone_by),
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


# --- Undo marks and how actions are grouped ---------------------------------

def utc_now() -> datetime:
    """Now in UTC without an offset, as every time in the database."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def day_start(now: datetime | None = None) -> datetime:
    """Local midnight of today, in UTC without an offset like the database."""
    offset = timedelta(hours=settings.WORK_UTC_OFFSET_HOURS)
    local = (now or utc_now()) + offset
    return local.replace(hour=0, minute=0, second=0, microsecond=0) - offset


def may_change(owner_id: int | None, created_at: datetime, user_id: int, is_admin: bool) -> bool:
    """
    The rule of undo for anything a worker changes after the fact: the admin
    may change anything, a worker only what they did themselves today.
    """
    return is_admin or (owner_id == user_id and created_at >= day_start())


def set_undone(event: ActivityEvent, user_id: int | None) -> None:
    """Mark an entry as undone; no commit."""
    if event.undone_at is None:
        event.undone_at = utc_now()
        event.undone_by_id = user_id


def journal_undo(
    db: AsyncSession, event: ActivityEvent, user_id: int | None, *, quantity: int, length_mm: int, **extra
) -> ActivityEvent:
    """Add the `undo` entry telling that `event` (or a part of it) was undone; no commit."""
    return add_event(
        db, UNDO, user_id,
        material_id=event.material_id, stock_item_id=event.stock_item_id,
        cut_operation_id=event.cut_operation_id, product_id=event.product_id,
        quantity=quantity, length_mm=length_mm,
        details={"event_id": event.id, "of": event.action, **extra},
    )


def _detail(name: str):
    return ActivityEvent.details[name].as_integer()


async def parts_of(db: AsyncSession, event: ActivityEvent) -> list[ActivityEvent]:
    """
    The entries an action consists of, oldest first: the cuts, goods and
    missing pieces of an assembly, the rows of a document. Other actions have none.
    """
    details = event.details or {}
    if event.action == ASSEMBLE and details.get("assembly_id") is not None:
        cut_ids = details.get("cut_operation_ids") or []
        condition = (
            (ActivityEvent.action.in_((PRODUCT_ISSUE, MISSING)) & (_detail("assembly_id") == details["assembly_id"]))
        )
        if cut_ids:
            condition = condition | ((ActivityEvent.action == CUT) & ActivityEvent.cut_operation_id.in_(cut_ids))
    elif event.action == IMPORT and details.get("document_import_id") is not None:
        condition = ActivityEvent.action.in_((RECEIVE, PRODUCT_RECEIVE)) & (
            _detail("document_import_id") == details["document_import_id"]
        )
    else:
        return []
    result = await db.execute(
        select(ActivityEvent).options(*EVENT_LOAD).where(condition).order_by(ActivityEvent.id)
    )
    return list(result.scalars().unique().all())


async def parent_of(db: AsyncSession, event: ActivityEvent) -> ActivityEvent | None:
    """The assembly or document entry this entry is a part of, if any."""
    details = event.details or {}
    if event.action in (PRODUCT_ISSUE, MISSING) and details.get("assembly_id") is not None:
        condition = (ActivityEvent.action == ASSEMBLE) & (_detail("assembly_id") == details["assembly_id"])
    elif event.action == CUT and event.cut_operation_id is not None:
        assembly_id = await db.scalar(
            select(CutOperation.assembly_id).where(CutOperation.id == event.cut_operation_id)
        )
        if assembly_id is None:
            return None
        condition = (ActivityEvent.action == ASSEMBLE) & (_detail("assembly_id") == assembly_id)
    elif event.action in (RECEIVE, PRODUCT_RECEIVE) and details.get("document_import_id") is not None:
        condition = (ActivityEvent.action == IMPORT) & (_detail("document_import_id") == details["document_import_id"])
    else:
        return None
    result = await db.execute(select(ActivityEvent).where(condition).order_by(ActivityEvent.id).limit(1))
    return result.scalar_one_or_none()


async def close_parent(db: AsyncSession, event: ActivityEvent, user_id: int | None) -> None:
    """
    After a part was undone: when nothing of its assembly or document is left,
    mark the whole as undone too. An undone document may then be imported again.
    No commit.
    """
    parent = await parent_of(db, event)
    if parent is None or parent.undone_at is not None:
        return
    await db.flush()
    parts = [part for part in await parts_of(db, parent) if part.action != MISSING]
    if all(part.undone_at is not None for part in parts):
        set_undone(parent, user_id)
        if parent.action == IMPORT:
            document = await db.get(DocumentImport, parent.details["document_import_id"])
            if document is not None and document.cancelled_at is None:
                document.cancelled_at = utc_now()
