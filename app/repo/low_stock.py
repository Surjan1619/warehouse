"""
Low stock (item 8, owner's decisions of 17.12.2026): the admin sets a minimum
per material (total metres of free pieces) and per product (in its own unit);
what is below it is listed on the home page, marked in "Склад" and shown while
collecting. A material or product without a minimum never warns.
"""
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models.Alchemy_models import Material, Product, StockItem
from app.repo import inventory

# Only free pieces count: a reserved one already belongs to an order
FREE = "in_stock"


async def free_length_mm(db: AsyncSession, material_ids: list[int] | None = None) -> dict[int, int]:
    """Material id -> total length of its free pieces, in millimetres."""
    query = (
        select(StockItem.material_id, func.coalesce(func.sum(StockItem.length_mm), 0))
        .where(StockItem.status == FREE)
        .group_by(StockItem.material_id)
    )
    if material_ids is not None:
        query = query.where(StockItem.material_id.in_(material_ids))
    return {material_id: int(total) for material_id, total in (await db.execute(query)).all()}


async def low_stock(db: AsyncSession) -> list[dict]:
    """Everything below its minimum, the most short of it (least left for its minimum) first."""
    found = []
    materials = (await db.execute(select(Material).where(Material.min_stock_mm.is_not(None)))).scalars().all()
    left = await free_length_mm(db, [m.id for m in materials])
    for material in materials:
        have = left.get(material.id, 0)
        if have < material.min_stock_mm:
            found.append({
                "kind": "material", "id": material.id, "name": material.name, "unit": "мм",
                "left": have, "minimum": material.min_stock_mm,
            })
    products = (await db.execute(select(Product).where(Product.min_quantity.is_not(None)))).scalars().all()
    for product in products:
        have = product.quantity or 0
        if have < product.min_quantity:
            found.append({
                "kind": "product", "id": product.id, "name": product.name or "", "unit": product.unit or "шт",
                "left": have, "minimum": product.min_quantity,
            })
    found.sort(key=lambda entry: (entry["left"] / entry["minimum"] if entry["minimum"] else 1, entry["name"]))
    return found


async def set_material_minimum(db: AsyncSession, material_id: int, minimum_mm: int | None) -> Material:
    material = await db.get(Material, material_id)
    if material is None:
        raise NotFoundError("Material not found")
    material.min_stock_mm = minimum_mm or None  # 0 means no warning, like empty
    await db.commit()
    await db.refresh(material)
    return material


async def set_product_minimum(db: AsyncSession, product_id: int, minimum: int | None) -> Product:
    product = await db.get(Product, product_id)
    if product is None:
        raise NotFoundError("Product not found")
    product.min_quantity = minimum or None
    await db.commit()
    # With its type and place, as the product list shows it
    return await inventory.get_product(db, product_id)
