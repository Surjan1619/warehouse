from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.repo import customers as repo
from app.schemas.customer import CustomerCreate, CustomerRead, CustomerUpdate

router = APIRouter()


@router.get("/", response_model=List[CustomerRead])
async def find(
    q: str = Query("", max_length=100, description="Part of the phone or of the name"),
    db: AsyncSession = Depends(get_db),
):
    """Customers matching the typed phone digits or name; without `q`, the latest ones."""
    return await repo.find_customers(db, q)


@router.post("/", response_model=CustomerRead, status_code=201)
async def create(customer_in: CustomerCreate, db: AsyncSession = Depends(get_db)):
    """A new customer. The phone is kept as digits; 409 if it already belongs to someone."""
    return await repo.create_customer(db, **customer_in.model_dump())


@router.get("/{customer_id}", response_model=CustomerRead)
async def get(customer_id: int, db: AsyncSession = Depends(get_db)):
    return await repo.get_customer(db, customer_id)


@router.patch("/{customer_id}", response_model=CustomerRead)
async def update(customer_id: int, changes: CustomerUpdate, db: AsyncSession = Depends(get_db)):
    """Correct a customer, e.g. a new address; only the sent fields change."""
    return await repo.update_customer(db, customer_id, changes.model_dump(exclude_unset=True))
