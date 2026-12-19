"""
Gate templates for "Сборка 2": from the size of a gate, work out what it is
made of — which profiles to cut and to what length, and which goods to take.

The formulas come from the owner's gate calculator (gate-calculator,
recalculate_from_inputs), in millimetres here. Each line of a template is
matched to the catalogue by words in the name: the closest material or
product is offered, the worker can pick another. A line with nothing in the
catalogue is still shown ("not_in_catalogue"), so it is not forgotten.

This is the experimenting phase (owner, 16.12.2026): the template is code
and will change. Nothing is changed in the database here; the assembly is
saved by the existing POST /assemblies.
"""
import math
import re
from dataclasses import dataclass
from typing import Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.errors import DomainError
from app.models.Alchemy_models import Material, Product

ROLLER_GARAGE = "roller_garage"
TEMPLATES = {ROLLER_GARAGE: "Роллетные гаражные ворота"}

# Box size in centimetres (the calculator's "chaps") -> words in the names
# of the box and of its side caps
BOXES = {
    30: {"box": "/300", "caps": "300"},
    35: {"box": "/360", "caps": "360"},
    40: {"box": "/40", "caps": "40"},
}

MOTOR = "motor"
MANUAL = "manual"

NOT_IN_CATALOGUE = "not_in_catalogue"
OTHER_COLOUR = "other_colour"


@dataclass(frozen=True)
class Gate:
    width_mm: int
    height_mm: int
    box_cm: int
    slat_height_mm: int
    opening: str

    @property
    def slats(self) -> int:
        # Calculator: ceil((height_cm - chaps) / palette_width_cm) + 2
        return math.ceil((self.height_mm - self.box_cm * 10) / self.slat_height_mm) + 2


@dataclass(frozen=True)
class Line:
    role: str
    title: str
    kind: str                    # "material" (cut to length) or "product" (taken in units)
    words: tuple[str, ...]       # all of them must be in the name, case ignored
    quantity: Callable[[Gate], int]
    length: Callable[[Gate], int] | None = None
    size: str | None = None      # key in BOXES: the name must also hold that size
    when: Callable[[Gate], bool] = lambda gate: True


def _one(gate: Gate) -> int:
    return 1


ROLLER_GARAGE_LINES = (
    # Profiles, cut to length
    Line("box", "Короб", "material", ("короб",), _one, lambda g: g.width_mm - 10, size="box"),
    Line("shaft", "Вал", "material", ("вал",), _one, lambda g: g.width_mm - 120),
    Line("slats", "Ламели", "material", ("профиль роллетный",), lambda g: g.slats, lambda g: g.width_mm - 110),
    Line("bottom", "Концевой профиль", "material", ("профиль концевой",), _one, lambda g: g.width_mm - 110),
    Line("seal", "Резинка концевого профиля", "material", ("резин",), _one, lambda g: g.width_mm - 110),
    Line("rails", "Шина направляющая", "material", ("шина",), lambda g: 2, lambda g: g.height_mm - g.box_cm * 10),
    # Goods, in units
    Line("caps", "Крышки боковые", "product", ("крышка боковая",), _one, size="caps"),
    Line("motor", "Электропривод", "product", ("электропривод",), _one, when=lambda g: g.opening == MOTOR),
    Line("adapter", "Адаптер вала", "product", ("адаптер",), _one),
    Line("capsule", "Капсула вала", "product", ("капсула",), _one),
    Line("bearing", "Суппорт с подшипником", "product", ("суппорт",), _one),
    # Calculator: Vali Kalco = ceil(height_m * 10 / 5)
    Line("rings", "Кольца дистанционные", "product", ("кольцо",), lambda g: math.ceil(g.height_mm / 500)),
    # Calculator: Kaxich = round(height_m * length_m)
    Line("hangers", "Пружины тяговые", "product", ("пружина",),
         lambda g: math.floor(g.height_mm * g.width_mm / 1_000_000 + 0.5)),
    Line("roller", "Ролик направляющий", "product", ("ролик",), _one),
    Line("plugs", "Заглушки ламелей", "product", ("заглушк",), lambda g: g.slats),
    Line("brake", "Тормоз", "product", ("тормоз",), _one),
    Line("cardan", "Кардан", "product", ("кардан",), _one),
    Line("handle", "Ручка", "product", ("ручка",), _one),
    Line("plate", "Пластина", "product", ("пластина",), _one),
)

COLOUR = re.compile(r"цвет\s*([\w-]+)", re.IGNORECASE)
# "цвет 00": not painted (shaft, rollers) — goes with any colour
NEUTRAL_COLOURS = {"00"}


def colour_of(entry: Material | Product) -> str | None:
    """A material keeps its colour in a column; a product only in its name ("…, цвет 213")."""
    colour = getattr(entry, "color", None)
    if colour:
        return str(colour).strip()
    found = COLOUR.search(entry.name or "")
    return found.group(1) if found else None


def natural_key(text: str | None) -> list:
    """Numbers in a name compare as numbers: AM2-PP/60 comes before AM2-PP/100."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", (text or "").lower())]


def matches(name: str | None, words: tuple[str, ...]) -> bool:
    text = (name or "").lower()
    return all(word in text for word in words)


def check_gate(gate: Gate) -> None:
    if gate.box_cm not in BOXES:
        raise DomainError("Unknown box size", status_code=422)
    if gate.opening not in (MOTOR, MANUAL):
        raise DomainError("Unknown opening", status_code=422)
    if gate.height_mm <= gate.box_cm * 10:
        raise DomainError("The gate is not higher than its box", status_code=422)
    if gate.width_mm <= 120:
        raise DomainError("The gate is too narrow", status_code=422)


def _candidates(line: Line, gate: Gate, materials: list[Material], products: list[Product]) -> list:
    pool = materials if line.kind == "material" else products
    words = line.words + ((BOXES[gate.box_cm][line.size],) if line.size else ())
    return sorted((entry for entry in pool if matches(entry.name, words)), key=lambda e: (natural_key(e.name), e.id))


def _choose(candidates: list, chosen_id: int | None, colour: str | None):
    """The worker's choice if it is one of the candidates, else one of the asked colour, else the first."""
    by_id = {entry.id: entry for entry in candidates}
    if chosen_id in by_id:
        return by_id[chosen_id]
    if colour:
        for entry in candidates:
            if colour_of(entry) == colour:
                return entry
    return candidates[0] if candidates else None


async def bill_of_materials(
    db: AsyncSession,
    template: str,
    gate: Gate,
    colour: str | None = None,
    choices: dict[str, int] | None = None,
) -> dict:
    """What the gate is made of, line by line, matched to the catalogue. Nothing is changed."""
    if template not in TEMPLATES:
        raise DomainError("Unknown gate template", status_code=422)
    check_gate(gate)
    choices = choices or {}
    colour = (colour or "").strip() or None

    materials = list((await db.execute(select(Material))).scalars().all())
    products = list(
        (await db.execute(select(Product).options(joinedload(Product.product_type), joinedload(Product.location))))
        .scalars().unique().all()
    )

    lines = []
    colours: set[str] = set()
    for line in ROLLER_GARAGE_LINES:
        if not line.when(gate):
            continue
        candidates = _candidates(line, gate, materials, products)
        colours.update(
            c for c in map(colour_of, candidates) if c and c not in NEUTRAL_COLOURS and line.kind == "material"
        )
        chosen = _choose(candidates, choices.get(line.role), colour)
        note = None
        if chosen is None:
            note = NOT_IN_CATALOGUE
        elif colour and colour_of(chosen) not in (None, colour, *NEUTRAL_COLOURS):
            note = OTHER_COLOUR
        lines.append({
            "role": line.role,
            "title": line.title,
            "kind": line.kind,
            "length_mm": line.length(gate) if line.length else None,
            "quantity": line.quantity(gate),
            "chosen_id": chosen.id if chosen else None,
            "candidates": [
                {"id": c.id, "name": c.name or "", "colour": colour_of(c),
                 "unit": getattr(c, "unit", None), "available": getattr(c, "quantity", None)}
                for c in candidates
            ],
            "note": note,
        })
    return {
        "template": template,
        "title": TEMPLATES[template],
        "slats": gate.slats,
        "lines": lines,
        # Colours of the profiles in the catalogue, to choose the gate's colour from
        "colours": sorted(colours, key=lambda c: (len(c), c)),
    }
