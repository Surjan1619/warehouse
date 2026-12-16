"""
Quick lengths: the lengths of each material workers use most often, offered
as buttons so that a frequent length is a tap instead of typing.

They come from the journal, nothing has to be set up: for cutting, the piece
lengths asked for in cuts; for receiving, the length of the received pieces.
Undone entries do not count, and only the last WINDOW_DAYS days do, so the
list follows what is done now.
"""
from collections import Counter
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.Alchemy_models import ActivityEvent
from app.repo import activity

WINDOW_DAYS = 90
# Buttons per material
MAX_LENGTHS = 6

CUT = "cut"
RECEIVE = "receive"
KINDS = (CUT, RECEIVE)


def _lengths_of(kind: str, details: dict) -> set[int]:
    """The lengths one journal entry counts for, each once: one big job does not outweigh many small ones."""
    if kind == CUT:
        values = details.get("pieces_mm") or []
    else:
        values = [details.get("piece_length_mm")]
    return {value for value in values if isinstance(value, int) and value > 0}


def pick(counts: Counter, limit: int = MAX_LENGTHS) -> list[int]:
    """The most frequent lengths (a tie goes to the shorter), shown from short to long."""
    frequent = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]
    return sorted(length for length, _ in frequent)


async def quick_lengths(db: AsyncSession, kind: str, limit: int = MAX_LENGTHS) -> dict[int, list[int]]:
    """Material id -> its most used lengths in millimetres, for cutting or for receiving."""
    action = activity.CUT if kind == CUT else activity.RECEIVE
    since = activity.utc_now() - timedelta(days=WINDOW_DAYS)
    result = await db.execute(
        select(ActivityEvent.material_id, ActivityEvent.details).where(
            ActivityEvent.action == action,
            ActivityEvent.created_at >= since,
            ActivityEvent.undone_at.is_(None),
            ActivityEvent.material_id.is_not(None),
        )
    )
    counts: dict[int, Counter] = {}
    for material_id, details in result.all():
        counts.setdefault(material_id, Counter()).update(_lengths_of(kind, details or {}))
    return {material_id: pick(counter, limit) for material_id, counter in counts.items() if counter}
