"""Materials, orders and individually tracked stock items."""
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.errors import DomainError, NotFoundError
from app.models.Alchemy_models import CutOperation, Location, Material, Order, StockItem
from app.repo import activity

# Relationships needed by StockItemRead; lazy loading does not work in async mode
ITEM_LOAD = (
    joinedload(StockItem.material),
    joinedload(StockItem.location),
    joinedload(StockItem.order),
    joinedload(StockItem.created_by),
)

ACTIVE_ORDER_STATUSES = ("new", "in_progress")


# --- Materials ---
async def get_all_materials(db: AsyncSession):
    result = await db.execute(select(Material).order_by(Material.name))
    return result.scalars().all()


async def get_material(db: AsyncSession, material_id: int) -> Material:
    material = await db.get(Material, material_id)
    if material is None:
        raise NotFoundError("Material not found")
    return material


async def create_material(db: AsyncSession, data: dict) -> Material:
    material = Material(**data)
    db.add(material)
    await _commit(db, "Material with this SKU already exists")
    await db.refresh(material)
    return material


async def update_material(db: AsyncSession, material_id: int, data: dict) -> Material:
    material = await get_material(db, material_id)
    for key, value in data.items():
        setattr(material, key, value)
    await _commit(db, "Material with this SKU already exists")
    await db.refresh(material)
    return material


async def delete_material(db: AsyncSession, material_id: int) -> None:
    material = await get_material(db, material_id)
    in_use = await db.scalar(
        select(func.count()).select_from(StockItem).where(StockItem.material_id == material_id)
    )
    if in_use:
        raise DomainError("Cannot delete material: stock items refer to it", status_code=409)
    await db.delete(material)
    await db.commit()


# --- Orders ---
async def get_all_orders(db: AsyncSession, status: str | None = None):
    query = select(Order).order_by(Order.id.desc())
    if status:
        query = query.where(Order.status == status)
    result = await db.execute(query)
    return result.scalars().all()


async def get_order(db: AsyncSession, order_id: int) -> Order:
    order = await db.get(Order, order_id)
    if order is None:
        raise NotFoundError("Order not found")
    return order


async def create_order(db: AsyncSession, data: dict) -> Order:
    number = data.pop("number", None)
    # Without an explicit number, use a unique placeholder until the id is known
    order = Order(number=number or f"tmp-{uuid4().hex}", **data)
    db.add(order)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise DomainError("Order with this number already exists", status_code=409)
    if number is None:
        order.number = f"ORD-{order.id:05d}"
    await _commit(db, "Order with this number already exists")
    await db.refresh(order)
    return order


async def update_order(db: AsyncSession, order_id: int, data: dict, user_id: int | None = None) -> Order:
    order = await get_order(db, order_id)
    new_status = data.get("status")
    # A closed order is final: its pieces were already used or returned to stock,
    # so reopening it or switching done <-> cancelled would leave them inconsistent.
    # Repeating the current status and editing other fields stay allowed.
    if new_status is not None and new_status != order.status and order.status not in ACTIVE_ORDER_STATUSES:
        raise DomainError(f"Order {order.number} is closed (status: {order.status})")
    for key, value in data.items():
        setattr(order, key, value)

    if new_status in ("done", "cancelled"):
        # Closing an order settles its reserved pieces:
        # done -> they are consumed, cancelled -> they return to free stock
        result = await db.execute(
            select(StockItem).where(StockItem.order_id == order_id, StockItem.status == "reserved")
        )
        for item in result.scalars():
            if new_status == "done":
                item.status = "used"
                activity.add_event(
                    db,
                    activity.USE,
                    user_id,
                    material_id=item.material_id,
                    stock_item_id=item.id,
                    length_mm=item.length_mm,
                    details={"order_id": order_id},
                )
            else:
                item.status = "in_stock"
                item.order_id = None

    await db.commit()
    await db.refresh(order)
    return order


async def get_order_items(db: AsyncSession, order_id: int):
    result = await db.execute(
        select(StockItem).options(*ITEM_LOAD).where(StockItem.order_id == order_id).order_by(StockItem.id)
    )
    return result.scalars().all()


# --- Stock items ---
def parse_item_number(text: str) -> int:
    """
    Turn a piece number as people write it into its id.
    "T-000123", "t123", "Т 123" (Cyrillic letter) and "123" all mean piece 123.
    """
    digits = text.strip().upper().lstrip("TТ").strip(" -№#")
    if not digits.isascii() or not digits.isdigit():
        raise DomainError("Piece number must look like T-000123 or 123", status_code=422)
    number = int(digits)
    # Larger values do not fit the integer id column
    if not 0 < number <= 2_147_483_647:
        raise DomainError("Piece number must look like T-000123 or 123", status_code=422)
    return number


async def list_items(
    db: AsyncSession,
    status: str | None = None,
    material_id: int | None = None,
    order_id: int | None = None,
    location_id: int | None = None,
    min_length_mm: int | None = None,
    number: str | None = None,
):
    query = select(StockItem).options(*ITEM_LOAD).order_by(StockItem.id)
    if number is not None:
        query = query.where(StockItem.id == parse_item_number(number))
    if status:
        query = query.where(StockItem.status == status)
    if material_id is not None:
        query = query.where(StockItem.material_id == material_id)
    if order_id is not None:
        query = query.where(StockItem.order_id == order_id)
    if location_id is not None:
        query = query.where(StockItem.location_id == location_id)
    if min_length_mm is not None:
        query = query.where(StockItem.length_mm >= min_length_mm)
    result = await db.execute(query)
    return await _attach_cuts(db, result.scalars().all())


async def _attach_cuts(db: AsyncSession, items):
    """
    Who made the standing cut of each cut piece and when (`cut_by_id`,
    `cut_at`): the site shows "Отменить резку" to a worker only for their own
    cut of today. Plain attributes, not columns; None for the other pieces.
    """
    ids = [item.id for item in items if item.status == "cut"]
    found = {}
    if ids:
        rows = await db.execute(
            select(CutOperation.source_item_id, CutOperation.user_id, CutOperation.created_at).where(
                CutOperation.source_item_id.in_(ids), CutOperation.cancelled_at.is_(None)
            )
        )
        found = {row.source_item_id: row for row in rows}
    for item in items:
        cut = found.get(item.id)
        item.cut_by_id = cut.user_id if cut else None
        item.cut_at = cut.created_at if cut else None
    return items


def _material_items(status: str | None, material_id: int | None, location_id: int | None):
    """Conditions shared by the summary and the paged list."""
    conditions = []
    if status:
        conditions.append(StockItem.status == status)
    if material_id is not None:
        conditions.append(StockItem.material_id == material_id)
    if location_id is not None:
        conditions.append(StockItem.location_id == location_id)
    return conditions


async def summarize_items(db: AsyncSession, status: str | None = None, location_id: int | None = None):
    """
    Per material: how many pieces there are, their total length, the shortest
    and the longest. Only materials that have such pieces, by material name.
    """
    conditions = _material_items(status, None, location_id)
    totals = (
        select(
            StockItem.material_id,
            func.count().label("count"),
            func.sum(StockItem.length_mm).label("total_length_mm"),
            func.min(StockItem.length_mm).label("min_length_mm"),
            func.max(StockItem.length_mm).label("max_length_mm"),
        )
        .where(*conditions)
        .group_by(StockItem.material_id)
        .subquery()
    )
    result = await db.execute(
        select(Material, totals)
        .join(totals, totals.c.material_id == Material.id)
        .order_by(Material.name, Material.id)
    )
    return [
        {
            "material": row.Material,
            "count": row.count,
            "total_length_mm": row.total_length_mm,
            "min_length_mm": row.min_length_mm,
            "max_length_mm": row.max_length_mm,
        }
        for row in result
    ]


async def page_items(
    db: AsyncSession,
    status: str | None = None,
    material_id: int | None = None,
    location_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
):
    """
    One page of stock items, longest first (equal lengths oldest first),
    with the number of items that match the filters.
    """
    conditions = _material_items(status, material_id, location_id)
    result = await db.execute(
        select(StockItem)
        .options(*ITEM_LOAD)
        .where(*conditions)
        .order_by(StockItem.length_mm.desc(), StockItem.id)
        .limit(limit)
        .offset(offset)
    )
    total = await db.scalar(select(func.count()).select_from(StockItem).where(*conditions))
    return {"items": await _attach_cuts(db, result.scalars().all()), "total": total}


async def get_item(db: AsyncSession, item_id: int) -> StockItem:
    # populate_existing: an object already in the session keeps its old
    # relationship values (expire_on_commit is off), so force a reload
    result = await db.execute(
        select(StockItem)
        .options(*ITEM_LOAD)
        .where(StockItem.id == item_id)
        .execution_options(populate_existing=True)
    )
    item = result.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Stock item not found")
    return item


async def get_items_by_ids(db: AsyncSession, ids: list[int]):
    if not ids:
        return []
    result = await db.execute(
        select(StockItem)
        .options(*ITEM_LOAD)
        .where(StockItem.id.in_(ids))
        .order_by(StockItem.id)
        .execution_options(populate_existing=True)
    )
    return result.scalars().all()


async def receive_items(
    db: AsyncSession,
    material_id: int,
    length_mm: int,
    count: int,
    location_id: int | None,
    note: str | None,
    user_id: int | None = None,
):
    """Put `count` identical pieces into stock; `user_id` is who received them."""
    await get_material(db, material_id)
    await _check_location(db, location_id)
    items = [
        StockItem(
            material_id=material_id,
            length_mm=length_mm,
            location_id=location_id,
            note=note,
            created_by_id=user_id,
        )
        for _ in range(count)
    ]
    db.add_all(items)
    await db.flush()  # assigns ids
    activity.add_event(
        db,
        activity.RECEIVE,
        user_id,
        material_id=material_id,
        # A delivery of several pieces is one entry; it points at a piece only when there is one
        stock_item_id=items[0].id if count == 1 else None,
        quantity=count,
        length_mm=length_mm * count,
        details={"piece_length_mm": length_mm, "item_ids": [item.id for item in items]},
    )
    await db.commit()
    return await get_items_by_ids(db, [item.id for item in items])


# A piece whose length may still be corrected: it has not been cut, used or written off
EDITABLE_LENGTH_STATUSES = ("in_stock", "reserved")


async def update_item(
    db: AsyncSession, item_id: int, data: dict, user_id: int | None = None, is_admin: bool = True
) -> StockItem:
    """
    Move a piece, change its note or correct its length. The length, like an
    undo, is for the admin or the worker who received the piece today.
    """
    item = await get_item(db, item_id)
    if "length_mm" in data:
        if not activity.may_change(item.created_by_id, item.created_at, user_id, is_admin):
            raise DomainError("You can correct the length only of pieces you received today", status_code=403)
        _check_length_change(item, data["length_mm"])
    if "location_id" in data:
        await _check_location(db, data["location_id"])
    for key, value in data.items():
        setattr(item, key, value)
    await db.commit()
    return await get_item(db, item_id)


def _check_length_change(item: StockItem, length_mm: int | None) -> None:
    """
    Only the length of a received piece that is still whole can be corrected.
    The length of a cut piece follows from the cut (source = pieces + kerf loss);
    to fix it, cancel the cut, correct the source and cut again.
    """
    if length_mm is None:
        raise DomainError("Length cannot be empty", status_code=422)
    if item.parent_id is not None:
        raise DomainError(
            "The length of a cut piece follows from the cut; cancel the cut and correct its source instead"
        )
    if item.status not in EDITABLE_LENGTH_STATUSES:
        raise DomainError(f"The length can be corrected only for a whole piece (current status: {item.status})")


async def assign_item(db: AsyncSession, item_id: int, order_id: int) -> StockItem:
    """Reserve a free piece for an order."""
    item = await get_item(db, item_id)
    if item.status != "in_stock":
        raise DomainError(f"Only a piece in stock can be reserved (current status: {item.status})")
    await check_order_is_open(db, order_id)
    item.status = "reserved"
    item.order_id = order_id
    await db.commit()
    return await get_item(db, item_id)


async def release_item(db: AsyncSession, item_id: int) -> StockItem:
    """Return a reserved piece to free stock."""
    item = await get_item(db, item_id)
    if item.status != "reserved":
        raise DomainError(f"Only a reserved piece can be released (current status: {item.status})")
    item.status = "in_stock"
    item.order_id = None
    await db.commit()
    return await get_item(db, item_id)


async def use_item(db: AsyncSession, item_id: int, user_id: int | None = None) -> StockItem:
    """Mark a reserved piece as consumed by its order."""
    item = await get_item(db, item_id)
    if item.status != "reserved":
        raise DomainError(f"Only a reserved piece can be marked as used (current status: {item.status})")
    item.status = "used"
    activity.add_event(
        db,
        activity.USE,
        user_id,
        material_id=item.material_id,
        stock_item_id=item.id,
        length_mm=item.length_mm,
        details={"order_id": item.order_id},
    )
    await db.commit()
    return await get_item(db, item_id)


async def scrap_item(db: AsyncSession, item_id: int, user_id: int | None = None) -> StockItem:
    """Write a free piece off as scrap."""
    item = await get_item(db, item_id)
    if item.status != "in_stock":
        raise DomainError(f"Only a piece in stock can be scrapped (current status: {item.status})")
    item.status = "scrap"
    activity.add_event(
        db,
        activity.SCRAP,
        user_id,
        material_id=item.material_id,
        stock_item_id=item.id,
        length_mm=item.length_mm,
    )
    await db.commit()
    return await get_item(db, item_id)


async def get_item_history(db: AsyncSession, item_id: int):
    item = await get_item(db, item_id)

    ancestors = []
    seen = {item.id}
    parent_id = item.parent_id
    while parent_id is not None and parent_id not in seen:
        parent = await get_item(db, parent_id)
        ancestors.append(parent)
        seen.add(parent.id)
        parent_id = parent.parent_id

    result = await db.execute(
        select(StockItem).options(*ITEM_LOAD).where(StockItem.parent_id == item_id).order_by(StockItem.id)
    )
    children = result.scalars().all()
    return item, ancestors, children


# --- Helpers ---
async def check_order_is_open(db: AsyncSession, order_id: int) -> Order:
    order = await get_order(db, order_id)
    if order.status not in ACTIVE_ORDER_STATUSES:
        raise DomainError(f"Order {order.number} is closed (status: {order.status})")
    return order


async def _check_location(db: AsyncSession, location_id: int | None) -> None:
    if location_id is not None and await db.get(Location, location_id) is None:
        raise NotFoundError("Location not found")


async def _commit(db: AsyncSession, conflict_detail: str) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise DomainError(conflict_detail, status_code=409)
