"""Customers: who assemblies are made for, found again by phone."""
import re

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError, NotFoundError
from app.models.Alchemy_models import Customer

PHONE_TAKEN = "A customer with this phone already exists"
SEARCH_LIMIT = 20


def normalize_phone(raw: str) -> str:
    """
    The digits of a phone in the local form, so that one number written in
    different ways is found as one: "+374 91 12-34-56", "00374911234 56" and
    "091 123456" all become "091123456".
    """
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("374") and len(digits) == 11:
        digits = "0" + digits[3:]
    if not 6 <= len(digits) <= 15:
        raise DomainError("Invalid phone number", status_code=422)
    return digits


async def get_customer(db: AsyncSession, customer_id: int) -> Customer:
    customer = await db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError("Customer not found")
    return customer


async def find_customers(db: AsyncSession, query: str = "", limit: int = SEARCH_LIMIT) -> list[Customer]:
    """
    Customers whose phone contains the typed digits or whose name contains the
    typed text. An empty query lists the latest customers.
    """
    statement = select(Customer)
    text = query.strip()
    if text:
        conditions = [Customer.name.ilike(f"%{text}%")]
        digits = re.sub(r"\D", "", text)
        if len(digits) >= 2:
            conditions.append(Customer.phone.contains(digits))
            # "+374 91…" typed in full: compare in the stored local form too
            if digits.startswith("374") and len(digits) > 3:
                conditions.append(Customer.phone.contains("0" + digits[3:]))
        statement = statement.where(or_(*conditions)).order_by(Customer.name, Customer.id)
    else:
        statement = statement.order_by(Customer.id.desc())
    result = await db.execute(statement.limit(limit))
    return list(result.scalars().all())


async def _save(db: AsyncSession, customer: Customer) -> Customer:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise DomainError(PHONE_TAKEN, status_code=409)
    await db.refresh(customer)
    return customer


async def create_customer(
    db: AsyncSession, kind: str, name: str, phone: str, address: str, note: str | None = None
) -> Customer:
    customer = Customer(kind=kind, name=name, phone=normalize_phone(phone), address=address, note=note)
    db.add(customer)
    return await _save(db, customer)


async def update_customer(db: AsyncSession, customer_id: int, changes: dict) -> Customer:
    """Change the given fields; a new phone must not belong to another customer."""
    customer = await get_customer(db, customer_id)
    for field, value in changes.items():
        if value is None and field != "note":
            raise DomainError(f"{field} cannot be empty", status_code=422)
        setattr(customer, field, normalize_phone(value) if field == "phone" else value)
    return await _save(db, customer)
