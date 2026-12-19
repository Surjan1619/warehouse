from typing import Literal

from pydantic import BaseModel, Field, ConfigDict

# What one unit of a product's quantity is: a piece, a pair or a set.
# 100 pairs are stored as 100, the unit says they are pairs.
Unit = Literal["шт", "пар", "кмт"]

# --- Product Type Schemas ---
class ProductTypeBase(BaseModel):
    """Base schema for product category validation."""
    name: str = Field(..., min_length=1, max_length=100)
    required_attributes: dict | None = None

class ProductTypeCreate(ProductTypeBase):
    """Schema for creating a new product type."""
    pass

class ProductTypeRead(ProductTypeBase):
    """Schema for reading product type data."""
    id: int

    model_config = ConfigDict(from_attributes=True)

# --- Location Schemas ---
class LocationBase(BaseModel):
    name: str = Field(..., max_length=50)
    capacity: int | None = Field(None, ge=0)

class LocationCreate(LocationBase):
    # Only new names are checked: a blank name already in the database must not break the list
    name: str = Field(..., min_length=1, max_length=50)

class LocationRead(LocationBase):
    id: int
    model_config = ConfigDict(from_attributes=True)

# --- Product and Characteristics Schemas ---
class ProductBase(BaseModel):
    """Base schema for product validation (common attributes)."""
    name: str = Field(..., min_length=1, max_length=100)
    length: float | None = Field(None, ge=0)
    width: float | None = Field(None, ge=0)
    thickness: float | None = Field(None, ge=0)
    shape: str | None = Field(None, max_length=50)
    weight: float | None = Field(None, ge=0)
    quantity: int | None = Field(None, ge=0)
    unit: Unit = "шт"
    product_type_id: int | None = None
    location_id: int | None = None

class ProductCreate(ProductBase):
    """Schema for registering a new product."""
    pass

class ProductUpdate(BaseModel):
    """Schema for updating partial product information."""
    length: float | None = Field(None, ge=0)
    width: float | None = Field(None, ge=0)
    thickness: float | None = Field(None, ge=0)
    shape: str | None = Field(None, max_length=50)
    weight: float | None = Field(None, ge=0)
    quantity: int | None = Field(None, ge=0)
    unit: Unit | None = None
    product_type_id: int | None = None
    location_id: int | None = None

class ProductMinimum(BaseModel):
    """The minimum of a product in its unit; empty or 0: no warning."""
    min_quantity: int | None = Field(None, ge=0, le=10_000_000)


class ProductRead(ProductBase):
    """Schema for reading product data, including nested category and location info."""
    id: int
    # The supplier's code, set for goods imported from a specification
    sku: str | None = None
    product_type: ProductTypeRead | None = None 
    location: LocationRead | None = None
    # Warn when fewer are left; set by the admin (PUT /products/{id}/minimum)
    min_quantity: int | None = None

    model_config = ConfigDict(from_attributes=True)
