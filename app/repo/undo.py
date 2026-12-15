"""
Undoing actions from the journal: a worker takes back their own mistake.

An action is a top-level journal entry: a receipt of pieces, a cut, goods in
or out, a piece written off, an assembly, a document. An assembly and a
document consist of parts (their cuts, goods and rows), and a receipt of
several pieces consists of the pieces: each part can be undone on its own,
or the whole action at once.

Nothing is deleted. Pieces become "cancelled" (as after `cancel_cut`), goods
get their quantity back with a movement of type "undo", the entry is marked
`undone_at` and an `undo` entry tells who undid what. A worker may undo only
their own actions of today (local time, `WORK_UTC_OFFSET_HOURS`); an
administrator may undo any (decision of the owner of 15.12.2026).
"""
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import DomainError, NotFoundError
from app.models.Alchemy_models import ActivityEvent, CutOperation, Movement, Order, Product, StockItem
from app.repo import activity, cutting
from app.repo.stock import ACTIVE_ORDER_STATUSES

# Movement type for goods returned by an undo
MOVEMENT_UNDO = "undo"

# Top-level actions that can be undone
UNDOABLE = frozenset({
    activity.RECEIVE, activity.CUT, activity.USE, activity.SCRAP, activity.ASSEMBLE,
    activity.PRODUCT_RECEIVE, activity.PRODUCT_ISSUE, activity.IMPORT,
})

# Shown in "my recent actions": nothing else is a thing a worker did by hand
LISTED = UNDOABLE

# Why an action cannot be undone; the site words them (frontend/src/undoText.js)
NOT_YOURS = "not_yours"          # someone else's action, for a worker
NOT_TODAY = "not_today"          # a worker undoes only today's actions
UNDONE = "undone"                # already undone
NOT_UNDOABLE = "not_undoable"    # e.g. a missing piece or a database reset
PIECES_CHANGED = "pieces_changed"  # received pieces were cut, used, reserved or scrapped since
CUT_FURTHER = "cut_further"      # a piece of the cut was cut again
NOT_ENOUGH = "not_enough"        # goods received were already given out
PRODUCT_DELETED = "product_deleted"
PIECE_CHANGED = "piece_changed"  # the piece written off or used is no longer so
PARTS_BLOCKED = "parts_blocked"  # some parts cannot be undone; undo the others one by one


def _block(code: str, items: list[str] | None = None, left: int | None = None) -> dict:
    return {"code": code, "items": items or [], "left": left}


def day_start(now: datetime | None = None) -> datetime:
    """Local midnight of today, in UTC without an offset like the database."""
    offset = timedelta(hours=settings.WORK_UTC_OFFSET_HOURS)
    local = (now or activity.utc_now()) + offset
    return local.replace(hour=0, minute=0, second=0, microsecond=0) - offset


def permission(event: ActivityEvent, user_id: int, is_admin: bool) -> dict | None:
    """Why this user may not undo the entry, or None."""
    if is_admin:
        return None
    if event.user_id != user_id:
        return _block(NOT_YOURS)
    if event.created_at < day_start():
        return _block(NOT_TODAY)
    return None


def _is_cut_side(event: ActivityEvent) -> bool:
    """The use and scrap entries written by a cut: they are undone with the cut."""
    return event.action in (activity.USE, activity.SCRAP) and event.cut_operation_id is not None


async def _items(db: AsyncSession, ids: list[int], lock: bool = False) -> list[StockItem]:
    query = select(StockItem).where(StockItem.id.in_(ids)).order_by(StockItem.id)
    if lock:
        query = query.with_for_update()
    result = await db.execute(query.execution_options(populate_existing=True))
    return list(result.scalars().all())


def _receipt_ids(event: ActivityEvent, item_ids: list[int] | None) -> list[int]:
    """The pieces of a receipt to undo: all of them, or the chosen ones."""
    all_ids = list((event.details or {}).get("item_ids") or [])
    if item_ids is None:
        return all_ids
    if not item_ids or not set(item_ids) <= set(all_ids):
        raise DomainError("These pieces are not part of this receipt", status_code=422)
    return list(dict.fromkeys(item_ids))


async def blocked(db: AsyncSession, event: ActivityEvent, item_ids: list[int] | None = None) -> dict | None:
    """Why the entry (or the chosen pieces of a receipt) cannot be undone now, or None."""
    if event.undone_at is not None:
        return _block(UNDONE)
    if event.action not in UNDOABLE or _is_cut_side(event):
        return _block(NOT_UNDOABLE)

    if event.action == activity.RECEIVE:
        pieces = [item for item in await _items(db, _receipt_ids(event, item_ids)) if item.status != "cancelled"]
        if not pieces:
            return _block(UNDONE)
        changed = [item.code for item in pieces if item.status != "in_stock"]
        return _block(PIECES_CHANGED, changed) if changed else None

    if event.action == activity.CUT:
        operation = await db.get(CutOperation, event.cut_operation_id)
        if operation is None or operation.cancelled_at is not None:
            return _block(UNDONE)
        further = await cutting.pieces_cut_further(db, operation.id)
        return _block(CUT_FURTHER, further) if further else None

    if event.action in (activity.PRODUCT_RECEIVE, activity.PRODUCT_ISSUE):
        product = await db.get(Product, event.product_id) if event.product_id is not None else None
        if product is None:
            return _block(PRODUCT_DELETED)
        await db.refresh(product)
        if event.action == activity.PRODUCT_RECEIVE and (product.quantity or 0) < event.quantity:
            return _block(NOT_ENOUGH, left=product.quantity or 0)
        return None

    if event.action in (activity.USE, activity.SCRAP):
        item = await db.get(StockItem, event.stock_item_id) if event.stock_item_id is not None else None
        expected = "used" if event.action == activity.USE else "scrap"
        if item is None:
            return _block(PIECE_CHANGED)
        await db.refresh(item)
        return None if item.status == expected else _block(PIECE_CHANGED, [item.code])

    # An assembly or a document: undoable when every part left is
    parts = [part for part in await activity.parts_of(db, event) if part.action != activity.MISSING]
    left = [part for part in parts if part.undone_at is None]
    for part in left:
        if await blocked(db, part) is not None:
            return _block(PARTS_BLOCKED)
    return None


async def _apply(db: AsyncSession, event: ActivityEvent, user_id: int | None, item_ids: list[int] | None) -> None:
    """Undo an entry that `blocked` allowed, inside the caller's transaction."""
    details = event.details or {}

    if event.action == activity.RECEIVE:
        pieces = [item for item in await _items(db, _receipt_ids(event, item_ids), lock=True) if item.status != "cancelled"]
        changed = [item.code for item in pieces if item.status != "in_stock"]
        if changed:
            raise DomainError(f"Pieces {', '.join(changed)} were changed since; they cannot be undone", status_code=409)
        for item in pieces:
            item.status = "cancelled"
        activity.journal_undo(
            db, event, user_id, quantity=len(pieces), length_mm=sum(item.length_mm for item in pieces),
            item_ids=[item.id for item in pieces], codes=[item.code for item in pieces],
        )
        await db.flush()
        if all(item.status == "cancelled" for item in await _items(db, details.get("item_ids") or [])):
            activity.set_undone(event, user_id)
            await activity.close_parent(db, event, user_id)
        return

    if event.action == activity.CUT:
        await cutting.apply_cancel_cut(db, event.cut_operation_id, user_id)
        return

    if event.action in (activity.PRODUCT_RECEIVE, activity.PRODUCT_ISSUE):
        result = await db.execute(select(Product).where(Product.id == event.product_id).with_for_update())
        product = result.scalar_one_or_none()
        if product is None:
            raise NotFoundError("Product not found")
        delta = -event.quantity if event.action == activity.PRODUCT_RECEIVE else event.quantity
        current = product.quantity or 0
        if current + delta < 0:
            raise DomainError(f"Not enough in stock: {current} left", status_code=409)
        product.quantity = current + delta
        db.add(Movement(
            product_id=product.id, change_type=MOVEMENT_UNDO, quantity_changed=delta, user_id=user_id,
            assembly_id=details.get("assembly_id"), document_import_id=details.get("document_import_id"),
        ))
        activity.set_undone(event, user_id)
        activity.journal_undo(
            db, event, user_id, quantity=event.quantity, length_mm=0,
            product_name=product.name, unit=product.unit or "шт", quantity_after=product.quantity,
        )
        await activity.close_parent(db, event, user_id)
        return

    if event.action in (activity.USE, activity.SCRAP):
        result = await db.execute(select(StockItem).where(StockItem.id == event.stock_item_id).with_for_update())
        item = result.scalar_one()
        if event.action == activity.USE:
            # Back to its order if that order is still open, otherwise free
            order = await db.get(Order, item.order_id) if item.order_id is not None else None
            if order is not None and order.status in ACTIVE_ORDER_STATUSES:
                item.status = "reserved"
            else:
                item.status = "in_stock"
                item.order_id = None
        else:
            item.status = "in_stock"
        activity.set_undone(event, user_id)
        activity.journal_undo(db, event, user_id, quantity=1, length_mm=item.length_mm)
        return

    # An assembly or a document: every part left, newest first. Undoing the
    # last part marks the whole (and frees the document for a new import).
    parts = [part for part in await activity.parts_of(db, event) if part.action != activity.MISSING]
    for part in reversed(parts):
        if part.undone_at is None:
            await _apply(db, part, user_id, None)
    await db.flush()
    activity.set_undone(event, user_id)


async def get_event(db: AsyncSession, event_id: int, lock: bool = False) -> ActivityEvent:
    query = select(ActivityEvent).where(ActivityEvent.id == event_id)
    if lock:
        query = query.with_for_update()
    result = await db.execute(query.execution_options(populate_existing=True))
    event = result.scalar_one_or_none()
    if event is None:
        raise NotFoundError("Journal entry not found")
    return event


async def undo(
    db: AsyncSession, event_id: int, user_id: int, is_admin: bool, item_ids: list[int] | None = None
) -> dict:
    """
    Undo a journal entry, or chosen pieces of a receipt, as one transaction.
    Returns the action the entry belongs to, as `action` shows it.
    """
    # The lock makes a second click wait and then find the entry undone
    event = await get_event(db, event_id, lock=True)
    reason = permission(event, user_id, is_admin)
    if reason is not None:
        raise DomainError("You can undo only your own actions of today", status_code=403)
    if item_ids is not None and event.action != activity.RECEIVE:
        raise DomainError("Pieces can be chosen only for a receipt", status_code=422)
    reason = await blocked(db, event, item_ids)
    if reason is not None:
        raise DomainError(f"This action cannot be undone ({reason['code']})", status_code=409)
    try:
        await _apply(db, event, user_id, item_ids)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return await action(db, event_id, user_id, is_admin)


# --- "My recent actions" ----------------------------------------------------

async def _top_level(db: AsyncSession, events: list[ActivityEvent]) -> list[ActivityEvent]:
    """Leave out the entries that are parts of an assembly or a document, or side entries of a cut."""
    cut_ids = [event.cut_operation_id for event in events if event.action == activity.CUT and event.cut_operation_id]
    in_assembly = set()
    if cut_ids:
        result = await db.execute(
            select(CutOperation.id).where(CutOperation.id.in_(cut_ids), CutOperation.assembly_id.is_not(None))
        )
        in_assembly = set(result.scalars().all())
    top = []
    for event in events:
        details = event.details or {}
        if event.action not in LISTED or _is_cut_side(event):
            continue
        if event.action == activity.CUT and event.cut_operation_id in in_assembly:
            continue
        if event.action == activity.PRODUCT_ISSUE and details.get("assembly_id") is not None:
            continue
        if event.action in (activity.RECEIVE, activity.PRODUCT_RECEIVE) and details.get("document_import_id") is not None:
            continue
        top.append(event)
    return top


async def view(db: AsyncSession, event: ActivityEvent, user_id: int, is_admin: bool) -> dict:
    """An action with its parts, and for each what stops its undo, as the site shows it."""
    not_allowed = permission(event, user_id, is_admin)
    parts = []
    details = event.details or {}
    if event.action == activity.RECEIVE and len(details.get("item_ids") or []) > 1:
        for item in await _items(db, details["item_ids"]):
            undone = item.status == "cancelled"
            reason = None if undone else not_allowed or (
                None if item.status == "in_stock" else _block(PIECES_CHANGED, [item.code])
            )
            parts.append({"event": event, "item": item, "undone": undone, "blocked": reason})
    elif event.action in (activity.ASSEMBLE, activity.IMPORT):
        for part in await activity.parts_of(db, event):
            undone = part.undone_at is not None
            if part.action == activity.MISSING:
                reason = _block(NOT_UNDOABLE)
            else:
                reason = None if undone else not_allowed or await blocked(db, part)
            parts.append({"event": part, "item": None, "undone": undone, "blocked": reason})

    if event.undone_at is not None:
        state, reason = "undone", None
    else:
        state = "partly_undone" if any(part["undone"] for part in parts) else "done"
        reason = not_allowed or await blocked(db, event)
    return {"event": event, "state": state, "blocked": reason, "parts": parts}


async def recent(db: AsyncSession, user_id: int, is_admin: bool, limit: int = 10) -> list[dict]:
    """The user's own actions of today, newest first, with their parts."""
    result = await db.execute(
        select(ActivityEvent)
        .options(*activity.EVENT_LOAD)
        .where(
            ActivityEvent.user_id == user_id,
            ActivityEvent.created_at >= day_start(),
            ActivityEvent.action.in_(LISTED),
        )
        .order_by(ActivityEvent.created_at.desc(), ActivityEvent.id.desc())
        .limit(500)
    )
    events = (await _top_level(db, list(result.scalars().unique().all())))[:limit]
    return [await view(db, event, user_id, is_admin) for event in events]


async def action(db: AsyncSession, event_id: int, user_id: int, is_admin: bool) -> dict:
    """One action as `recent` shows it; a part is shown as the action it belongs to."""
    event = await get_event(db, event_id)
    parent = await activity.parent_of(db, event)
    result = await db.execute(
        select(ActivityEvent).options(*activity.EVENT_LOAD).where(ActivityEvent.id == (parent or event).id)
        .execution_options(populate_existing=True)
    )
    return await view(db, result.scalar_one(), user_id, is_admin)
