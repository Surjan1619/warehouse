"""Gate templates ("Сборка 2"): the calculator's formulas and matching lines to the catalogue."""
import pytest

from app.repo.gates import Gate, colour_of, natural_key


def gate(width=3500, height=2400, box=30, slat=77, opening="motor"):
    return Gate(width_mm=width, height_mm=height, box_cm=box, slat_height_mm=slat, opening=opening)


async def bill(client, headers, **body):
    body = {"width_mm": 3500, "height_mm": 2400, **body}
    response = await client.post("/gates/bill", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def by_role(result):
    return {line["role"]: line for line in result["lines"]}


async def add_material(client, headers, name, color=None):
    response = await client.post("/materials/", json={"name": name, "color": color}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def add_product(client, headers, name, quantity=10):
    response = await client.post("/products/", json={"name": name, "quantity": quantity}, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()


# --- Formulas, as in gate-calculator (recalculate_from_inputs) ---
def test_slats_as_in_the_calculator():
    # ceil((240 - 30) / 7.7) + 2 = 28 + 2
    assert gate().slats == 30
    assert gate(height=2400, box=35).slats == 29
    assert gate(height=1000, box=30, slat=50).slats == 16


def test_colours_and_natural_order():
    class Item:
        def __init__(self, name, color=None):
            self.name, self.color = name, color

    assert colour_of(Item("Короб", "213")) == "213"
    assert colour_of(Item("Крышка боковая роллетная SF300a, цвет 292")) == "292"
    assert colour_of(Item("Адаптер ADA/70")) is None
    names = ["AM2-PP/100-12", "AM2-PP/60-15", "AM2-PP/80-15"]
    assert sorted(names, key=natural_key) == ["AM2-PP/60-15", "AM2-PP/80-15", "AM2-PP/100-12"]


async def test_lengths_and_counts_of_a_gate(client, worker):
    _, headers = worker
    lines = by_role(await bill(client, headers))
    assert lines["box"]["length_mm"] == 3490          # width - 1 cm
    assert lines["shaft"]["length_mm"] == 3380        # width - 12 cm
    assert lines["slats"]["length_mm"] == 3390        # width - 11 cm
    assert lines["slats"]["quantity"] == 30
    assert lines["bottom"]["length_mm"] == 3390
    assert (lines["rails"]["length_mm"], lines["rails"]["quantity"]) == (2100, 2)  # height - box
    assert lines["rings"]["quantity"] == 5            # ceil(2.4 * 10 / 5)
    assert lines["hangers"]["quantity"] == 8          # round(2.4 * 3.5)
    assert lines["plugs"]["quantity"] == 30           # one per slat
    assert lines["caps"]["length_mm"] is None


async def test_a_manual_gate_has_no_motor(client, worker):
    _, headers = worker
    assert "motor" in by_role(await bill(client, headers))
    assert "motor" not in by_role(await bill(client, headers, opening="manual"))


# --- Matching to the catalogue ---
async def test_an_empty_catalogue_leaves_every_line_without_an_item(client, worker):
    _, headers = worker
    result = await bill(client, headers)
    assert all(line["note"] == "not_in_catalogue" and line["chosen_id"] is None for line in result["lines"])
    assert result["colours"] == []


async def test_box_and_caps_follow_the_box_size(client, worker):
    _, headers = worker
    small = await add_material(client, headers, "Короб защитный роллетный SB45/300, цвет 213", "213")
    big = await add_material(client, headers, "Короб защитный роллетный SB45/360, цвет 213", "213")
    caps_small = await add_product(client, headers, "Крышка боковая роллетная SF300a, цвет 213")
    caps_big = await add_product(client, headers, "Крышка боковая роллетная St SF360m, цвет 213")
    lines = by_role(await bill(client, headers, box_cm=30))
    assert (lines["box"]["chosen_id"], lines["caps"]["chosen_id"]) == (small["id"], caps_small["id"])
    lines = by_role(await bill(client, headers, box_cm=35))
    assert (lines["box"]["chosen_id"], lines["caps"]["chosen_id"]) == (big["id"], caps_big["id"])
    assert [c["id"] for c in lines["box"]["candidates"]] == [big["id"]]


async def test_the_asked_colour_is_preferred_and_marked_when_missing(client, worker):
    _, headers = worker
    white = await add_material(client, headers, "Шина направляющая GR90x34IE, цвет 213", "213")
    brown = await add_material(client, headers, "Шина направляющая GR90x34IE, цвет 292", "292")
    slats = await add_material(client, headers, "Профиль роллетный AG/77, цвет 113", "113")
    shaft = await add_material(client, headers, "Вал октогональный RT70x1,2, цвет 00", "00")
    result = await bill(client, headers, colour="292")
    lines = by_role(result)
    assert lines["rails"]["chosen_id"] == brown["id"] and lines["rails"]["note"] is None
    # Only another colour: still offered, but marked
    assert lines["slats"]["chosen_id"] == slats["id"] and lines["slats"]["note"] == "other_colour"
    # Unpainted goes with any colour
    assert lines["shaft"]["chosen_id"] == shaft["id"] and lines["shaft"]["note"] is None
    assert result["colours"] == ["113", "213", "292"]
    assert by_role(await bill(client, headers, colour="213"))["rails"]["chosen_id"] == white["id"]


async def test_the_workers_choice_is_kept(client, worker):
    _, headers = worker
    small = await add_product(client, headers, "Внутривальный электропривод AM2-PP/60-15")
    big = await add_product(client, headers, "Внутривальный электропривод AM2-PP/100-12")
    lines = by_role(await bill(client, headers))
    assert lines["motor"]["chosen_id"] == small["id"]  # the smallest first
    lines = by_role(await bill(client, headers, choices={"motor": big["id"]}))
    assert lines["motor"]["chosen_id"] == big["id"]
    # A choice that is not a candidate of that line is ignored
    lines = by_role(await bill(client, headers, choices={"shaft": big["id"]}))
    assert lines["shaft"]["chosen_id"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"height_mm": 300, "box_cm": 30},     # not higher than the box
        {"width_mm": 100},                     # too narrow
        {"box_cm": 45},                        # no such box
        {"opening": "remote"},
        {"template": "window"},
    ],
)
async def test_impossible_gates_are_refused(client, worker, body):
    _, headers = worker
    response = await client.post("/gates/bill", json={"width_mm": 3500, "height_mm": 2400, **body}, headers=headers)
    assert response.status_code == 422


async def test_templates_are_listed(client, worker):
    _, headers = worker
    response = await client.get("/gates/templates", headers=headers)
    assert response.json() == [{"key": "roller_garage", "title": "Роллетные гаражные ворота"}]


async def test_needs_a_login(client):
    assert (await client.post("/gates/bill", json={"width_mm": 3500, "height_mm": 2400})).status_code == 401


async def test_box_40_takes_a_405_box(client, worker):
    _, headers = worker
    box = await add_material(client, headers, "Короб защитный роллетный SB45/405, цвет 213", "213")
    await add_material(client, headers, "Короб защитный роллетный SB45/300, цвет 213", "213")
    lines = by_role(await bill(client, headers, box_cm=40, height_mm=3000))
    assert lines["box"]["chosen_id"] == box["id"]
    assert lines["rails"]["length_mm"] == 2600  # height - 40 cm


async def test_unpainted_is_not_a_colour_to_choose(client, worker):
    _, headers = worker
    await add_material(client, headers, "Вал октогональный RT70x1,2, цвет 00", "00")
    await add_material(client, headers, "Короб защитный роллетный SB45/300, цвет 08", "08")
    assert (await bill(client, headers))["colours"] == ["08"]


async def test_goods_colour_comes_from_the_name(client, worker):
    _, headers = worker
    white = await add_product(client, headers, "Крышка боковая роллетная SF300a, цвет 213")
    brown = await add_product(client, headers, "Крышка боковая роллетная SF300a, цвет 292")
    assert by_role(await bill(client, headers, colour="292"))["caps"]["chosen_id"] == brown["id"]
    assert by_role(await bill(client, headers, colour="213"))["caps"]["chosen_id"] == white["id"]


async def test_a_found_seal_is_cut_like_the_bottom_profile(client, worker):
    _, headers = worker
    seal = await add_material(client, headers, "Резинка концевого профиля")
    line = by_role(await bill(client, headers))["seal"]
    assert (line["chosen_id"], line["length_mm"], line["note"]) == (seal["id"], 3390, None)


async def test_narrow_slats_make_more_of_them(client, worker):
    _, headers = worker
    # ceil((2400 - 300) / 39) + 2 = 54 + 2
    lines = by_role(await bill(client, headers, slat_height_mm=39))
    assert lines["slats"]["quantity"] == 56
    assert lines["plugs"]["quantity"] == 56


async def test_a_choice_for_a_line_that_is_not_there_changes_nothing(client, worker):
    _, headers = worker
    motor = await add_product(client, headers, "Внутривальный электропривод AM2-PP/60-15")
    result = await bill(client, headers, opening="manual", choices={"motor": motor["id"]})
    assert "motor" not in by_role(result)
