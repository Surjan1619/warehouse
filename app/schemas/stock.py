from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.schemas.product import LocationRead

ItemStatus = Literal["in_stock", "reserved", "used", "cut", "scrap", "cancelled"]
OrderStatus = Literal["new", "in_progress", "done", "cancelled"]


# --- Materials ---
class MaterialBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    kind: str | None = Field(None, max_length=50)
    sku: str | None = Field(None, max_length=50)
    color: str | None = Field(None, max_length=50)
    kerf_mm: int = Field(0, ge=0, le=100)
    min_usable_length_mm: int = Field(300, ge=0)


class MaterialCreate(MaterialBase):
    pass


class MaterialUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    kind: str | None = Field(None, max_length=50)
    sku: str | None = Field(None, max_length=50)
    color: str | None = Field(None, max_length=50)
    kerf_mm: int | None = Field(None, ge=0, le=100)
    min_usable_length_mm: int | None = Field(None, ge=0)


class MaterialMinimum(BaseModel):
    """The minimum of a material in millimetres; empty or 0: no warning."""
    min_stock_mm: int | None = Field(None, ge=0, le=100_000_000)


class LowStockEntry(BaseModel):
    """A material or product below its minimum."""
    kind: Literal["material", "product"]
    id: int
    name: str
    # "мм" for a material (left and minimum in millimetres), else the product's unit
    unit: str
    left: int
    minimum: int


class QuickLengths(BaseModel):
    """The lengths of one material used most often lately, shortest first."""
    material_id: int
    lengths_mm: list[int]


class MaterialRead(MaterialBase):
    id: int
    # Warn below this total length of free pieces; set by the admin (PUT /materials/{id}/minimum)
    min_stock_mm: int | None = None
    model_config = ConfigDict(from_attributes=True)


# --- Orders ---
class OrderBase(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=150)
    customer_phone: str | None = Field(None, max_length=50)
    address: str | None = Field(None, max_length=255)
    gate_type: str | None = Field(None, max_length=50)
    width_mm: int | None = Field(None, gt=0)
    height_mm: int | None = Field(None, gt=0)
    note: str | None = Field(None, max_length=500)


class OrderCreate(OrderBase):
    # Generated automatically when omitted
    number: str | None = Field(None, min_length=1, max_length=50)


class OrderUpdate(BaseModel):
    customer_name: str | None = Field(None, min_length=1, max_length=150)
    customer_phone: str | None = Field(None, max_length=50)
    address: str | None = Field(None, max_length=255)
    gate_type: str | None = Field(None, max_length=50)
    width_mm: int | None = Field(None, gt=0)
    height_mm: int | None = Field(None, gt=0)
    note: str | None = Field(None, max_length=500)
    status: OrderStatus | None = None


class OrderRead(OrderBase):
    id: int
    number: str
    status: OrderStatus
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Stock items ---
class StockItemReceive(BaseModel):
    """Put new pieces of one material and length into stock."""
    material_id: int
    length_mm: int = Field(..., gt=0)
    count: int = Field(1, ge=1, le=500)
    location_id: int | None = None
    note: str | None = Field(None, max_length=500)


class StockItemUpdate(BaseModel):
    location_id: int | None = None
    note: str | None = Field(None, max_length=500)
    # Correct a length entered wrongly at receipt; refused for pieces that come from a cut
    length_mm: int | None = Field(None, gt=0)


class StockItemAssign(BaseModel):
    order_id: int


class UserBrief(BaseModel):
    """Who performed an action; only what is safe to show to any user."""
    id: int
    username: str
    model_config = ConfigDict(from_attributes=True)


class StockItemRead(BaseModel):
    id: int
    code: str
    material: MaterialRead
    length_mm: int
    status: ItemStatus
    location: LocationRead | None = None
    order: OrderRead | None = None
    parent_id: int | None = None
    cut_operation_id: int | None = None
    note: str | None = None
    # Who received the piece or made the cut that produced it; None for older records
    created_by: UserBrief | None = None
    created_at: datetime
    # For a cut piece: who made its standing cut and when (lists only)
    cut_by_id: int | None = None
    cut_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class StockItemPage(BaseModel):
    items: list[StockItemRead]
    # Number of items matching the filters, regardless of limit and offset
    total: int


class MaterialStock(BaseModel):
    """What there is of one material: pieces, metres, shortest and longest piece."""
    material: MaterialRead
    count: int
    total_length_mm: int
    min_length_mm: int
    max_length_mm: int


class StockItemHistory(BaseModel):
    """Where a piece came from and what it was cut into."""
    item: StockItemRead
    # From the direct parent up to the original piece
    ancestors: list[StockItemRead]
    # Pieces cut directly from this one
    children: list[StockItemRead]


class OrderDetail(OrderRead):
    items: list[StockItemRead]
    total_length_mm: int


# --- Cutting ---
class CutPiece(BaseModel):
    length_mm: int = Field(..., gt=0)
    # Link the piece to an order; without `used` it is reserved for that order
    order_id: int | None = None
    # The piece is consumed right away instead of going back to stock
    used: bool = False
    # Defaults to the location of the source piece
    location_id: int | None = None
    note: str | None = Field(None, max_length=500)


class CutRequest(BaseModel):
    source_item_id: int
    pieces: list[CutPiece] = Field(..., min_length=1, max_length=100)
    # Defaults to the kerf of the material
    kerf_mm: int | None = Field(None, ge=0, le=100)
    # Write the remainder off as scrap even if it is long enough to keep
    scrap_remainder: bool = False
    note: str | None = Field(None, max_length=500)


class CutRead(BaseModel):
    id: int
    source_item: StockItemRead
    kerf_mm: int
    kerf_loss_mm: int
    user_id: int | None = None
    note: str | None = None
    created_at: datetime
    # Requested pieces plus the remainder, if any
    results: list[StockItemRead]
    # Set when the cut was undone
    cancelled_at: datetime | None = None
    cancelled_by_id: int | None = None
    model_config = ConfigDict(from_attributes=True)

    @field_serializer("cancelled_at")
    def cancelled_at_as_utc(self, value: datetime | None) -> str | None:
        # The database keeps UTC without an offset; state it for the browser
        return value.replace(tzinfo=timezone.utc).isoformat() if value else None


# --- Choosing what to cut from ---
class CutSuggestRequest(BaseModel):
    material_id: int
    # Lengths of the pieces that are needed, in millimetres
    pieces: list[Annotated[int, Field(gt=0)]] = Field(..., min_length=1, max_length=100)
    # Defaults to the kerf of the material
    kerf_mm: int | None = Field(None, ge=0, le=100)


class CutCandidate(BaseModel):
    """Interchangeable stock items (same length and location) the pieces can be cut from."""
    # The piece to take: the oldest of the group
    item: StockItemRead
    # Every item of the group, oldest first
    item_ids: list[int]
    count: int
    remainder_mm: int
    kerf_loss_mm: int
    # "none": the piece is used up; "stock": the remainder is kept; "scrap": it is too short to keep
    remainder_fate: Literal["none", "stock", "scrap"]


class CutSuggestResponse(BaseModel):
    # Length the pieces take together with the cuts between them
    required_mm: int
    # Most economical first: the smaller the remainder, the higher
    candidates: list[CutCandidate]
    # Longest free piece of this material, to explain an empty list
    longest_available_mm: int | None = None
    # Spreading the pieces over several items (POST /cuts/plan) is more economical than any single one
    split_is_better: bool = False


# --- Cutting pieces out of several stock items ---
class MultiCutPlanRequest(BaseModel):
    material_id: int
    pieces: list[CutPiece] = Field(..., min_length=1, max_length=100)
    # Defaults to the kerf of the material
    kerf_mm: int | None = Field(None, ge=0, le=100)


class PlannedCut(BaseModel):
    """One stock item of the plan and the pieces to cut from it."""
    item: StockItemRead
    pieces: list[CutPiece]
    remainder_mm: int
    kerf_loss_mm: int
    remainder_fate: Literal["none", "stock", "scrap"]


class MultiCutPlan(BaseModel):
    # Fullest items first
    cuts: list[PlannedCut]
    # Pieces longer than every free stock item
    unplaced: list[CutPiece]
    longest_available_mm: int | None = None
    # Free items exactly as long as a piece for stock: not cut, that piece is in stock already
    same_length_items: list[StockItemRead] = Field(default_factory=list)


class BatchCut(BaseModel):
    source_item_id: int
    pieces: list[CutPiece] = Field(..., min_length=1, max_length=100)
    note: str | None = Field(None, max_length=500)


class BatchCutRequest(BaseModel):
    """Several cuts that are saved together or not at all."""
    cuts: list[BatchCut] = Field(..., min_length=1, max_length=50)
    # Stock items the worker did not find in place: journalled for a check, not changed
    missing_item_ids: list[int] = Field(default_factory=list, max_length=200)
