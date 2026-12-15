from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_serializer

from app.schemas.stock import MaterialRead, UserBrief

Action = Literal[
    "receive", "cut", "use", "scrap", "assemble", "product_receive", "product_issue", "import", "missing", "reset", "undo"
]


class StockItemBrief(BaseModel):
    id: int
    code: str
    length_mm: int
    model_config = ConfigDict(from_attributes=True)


class ProductTypeBrief(BaseModel):
    id: int
    name: str
    model_config = ConfigDict(from_attributes=True)


class ProductBrief(BaseModel):
    id: int
    name: str | None = None
    product_type: ProductTypeBrief | None = None
    model_config = ConfigDict(from_attributes=True)


class ActivityEventRead(BaseModel):
    id: int
    created_at: datetime
    action: Action
    user: UserBrief | None = None
    material: MaterialRead | None = None
    stock_item: StockItemBrief | None = None
    cut_operation_id: int | None = None
    # Set for piece goods; None after the product was deleted (its name stays in details)
    product: ProductBrief | None = None
    quantity: int
    length_mm: int
    details: dict | None = None
    # Set when the action was undone, see app/repo/undo.py
    undone_at: datetime | None = None
    undone_by: UserBrief | None = None
    model_config = ConfigDict(from_attributes=True)

    @field_serializer("created_at", "undone_at")
    def time_as_utc(self, value: datetime | None) -> str | None:
        # The database keeps UTC without an offset. Stating the offset lets
        # the browser show the moment in the viewer's own time zone.
        return value.replace(tzinfo=timezone.utc).isoformat() if value is not None else None


class ActivityPage(BaseModel):
    items: list[ActivityEventRead]
    # Number of entries matching the filters, regardless of limit and offset
    total: int


# --- Undo (app/repo/undo.py) ---

class UndoBlock(BaseModel):
    """Why an action or a part cannot be undone: a code the site words, the pieces concerned, what is left."""
    code: str
    items: list[str] = []
    left: int | None = None


class PieceBrief(BaseModel):
    id: int
    code: str
    length_mm: int
    status: str
    model_config = ConfigDict(from_attributes=True)


class ActionPart(BaseModel):
    """A part of an action: a journal entry of an assembly or a document, or a piece of a receipt."""
    event: ActivityEventRead
    item: PieceBrief | None = None
    undone: bool
    blocked: UndoBlock | None = None


class ActionView(BaseModel):
    """An action of the journal with its parts; `blocked` is None when it can be undone as a whole."""
    event: ActivityEventRead
    state: Literal["done", "partly_undone", "undone"]
    blocked: UndoBlock | None = None
    parts: list[ActionPart] = []


class UndoRequest(BaseModel):
    # Only for a receipt: the pieces to take back; none means the whole action
    item_ids: list[int] | None = None
