"""Materials and storage locations: editing, deleting, validation and use by stock items."""
import pytest


async def add_material(client, headers, **body):
    response = await client.post("/materials/", json={"name": "Профиль", **body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def add_location(client, headers, name, **extra):
    response = await client.post("/locations/", json={"name": name, **extra}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


# --- Materials ---

async def test_new_material_gets_defaults(client, worker):
    _, headers = worker
    material = await add_material(client, headers)
    assert material["kerf_mm"] == 0
    assert material["min_usable_length_mm"] == 300


async def test_materials_are_listed_by_name(client, worker):
    _, headers = worker
    for name in ("Вал", "Анкер", "Брус"):
        await add_material(client, headers, name=name)
    listed = (await client.get("/materials/", headers=headers)).json()
    assert [m["name"] for m in listed] == ["Анкер", "Брус", "Вал"]


@pytest.mark.parametrize(
    "body",
    [
        {"name": ""},
        {"name": "x" * 101},
        {"name": "X", "kerf_mm": -1},
        {"name": "X", "kerf_mm": 101},
        {"name": "X", "min_usable_length_mm": -1},
    ],
)
async def test_invalid_material_is_rejected(client, worker, body):
    _, headers = worker
    assert (await client.post("/materials/", json=body, headers=headers)).status_code == 422


async def test_duplicate_sku_is_a_conflict(client, worker):
    _, headers = worker
    await add_material(client, headers, sku="P-40")
    response = await client.post("/materials/", json={"name": "Другой", "sku": "P-40"}, headers=headers)
    assert response.status_code == 409


async def test_materials_without_sku_do_not_conflict(client, worker):
    _, headers = worker
    await add_material(client, headers, name="Первый")
    await add_material(client, headers, name="Второй")
    assert len((await client.get("/materials/", headers=headers)).json()) == 2


async def test_patch_changes_only_given_fields(client, admin, worker):
    _, headers = worker
    _, admin_headers = admin
    material = await add_material(client, headers, sku="P-40", color="белый")

    response = await client.patch(
        f"/materials/{material['id']}", json={"kerf_mm": 3}, headers=admin_headers
    )

    assert response.status_code == 200
    assert response.json()["kerf_mm"] == 3
    assert response.json()["sku"] == "P-40" and response.json()["color"] == "белый"


async def test_patch_to_a_taken_sku_is_a_conflict_and_changes_nothing(client, admin, worker):
    _, headers = worker
    _, admin_headers = admin
    await add_material(client, headers, name="A", sku="A-1")
    b = await add_material(client, headers, name="B", sku="B-1")

    response = await client.patch(f"/materials/{b['id']}", json={"sku": "A-1"}, headers=admin_headers)

    assert response.status_code == 409
    listed = {m["name"]: m["sku"] for m in (await client.get("/materials/", headers=headers)).json()}
    assert listed == {"A": "A-1", "B": "B-1"}


async def test_patch_validates_ranges(client, admin, worker):
    _, headers = worker
    _, admin_headers = admin
    material = await add_material(client, headers)
    response = await client.patch(f"/materials/{material['id']}", json={"kerf_mm": 500}, headers=admin_headers)
    assert response.status_code == 422


async def test_kerf_change_applies_to_the_next_cut(client, admin, worker):
    """With a 5 mm kerf, 7000 cut into 3000 + 3000 leaves 1000 minus two cuts' worth."""
    _, headers = worker
    _, admin_headers = admin
    material = await add_material(client, headers)
    await client.patch(f"/materials/{material['id']}", json={"kerf_mm": 5}, headers=admin_headers)
    (pipe,) = (
        await client.post(
            "/stock-items/", json={"material_id": material["id"], "length_mm": 7000}, headers=headers
        )
    ).json()

    cut = (
        await client.post(
            "/cuts/",
            json={"source_item_id": pipe["id"], "pieces": [{"length_mm": 3000}, {"length_mm": 3000}]},
            headers=headers,
        )
    ).json()

    assert cut["kerf_mm"] == 5
    assert sum(r["length_mm"] for r in cut["results"]) + cut["kerf_loss_mm"] == 7000


async def test_unused_material_can_be_deleted(client, admin, worker):
    _, headers = worker
    _, admin_headers = admin
    material = await add_material(client, headers)
    assert (await client.delete(f"/materials/{material['id']}", headers=admin_headers)).status_code == 200
    assert (await client.get("/materials/", headers=headers)).json() == []


async def test_material_with_stock_cannot_be_deleted(client, admin, worker, material, receive):
    _, headers = worker
    _, admin_headers = admin
    await receive(3000)
    response = await client.delete(f"/materials/{material['id']}", headers=admin_headers)
    assert response.status_code == 409
    assert len((await client.get("/materials/", headers=headers)).json()) == 1


async def test_material_with_only_scrapped_stock_still_cannot_be_deleted(client, admin, worker, material, receive):
    """Scrapped pieces keep their history, so the material stays."""
    _, headers = worker
    _, admin_headers = admin
    (pipe,) = await receive(3000)
    await client.post(f"/stock-items/{pipe['id']}/scrap", headers=headers)
    response = await client.delete(f"/materials/{material['id']}", headers=admin_headers)
    assert response.status_code == 409


async def test_missing_material_is_404(client, admin, worker):
    _, headers = worker
    _, admin_headers = admin
    assert (await client.patch("/materials/999", json={"name": "X"}, headers=admin_headers)).status_code == 404
    assert (await client.delete("/materials/999", headers=admin_headers)).status_code == 404


async def test_receiving_into_a_missing_material_is_404(client, worker):
    _, headers = worker
    response = await client.post(
        "/stock-items/", json={"material_id": 999, "length_mm": 3000}, headers=headers
    )
    assert response.status_code == 404


# --- Locations ---

async def test_location_is_created_and_listed(client, worker):
    _, headers = worker
    shelf = await add_location(client, headers, "Стеллаж A", capacity=40)
    assert shelf["capacity"] == 40
    listed = (await client.get("/locations/", headers=headers)).json()
    assert listed == [shelf]


async def test_duplicate_location_name_is_a_conflict(client, worker):
    _, headers = worker
    await add_location(client, headers, "Стеллаж A")
    response = await client.post("/locations/", json={"name": "Стеллаж A"}, headers=headers)
    assert response.status_code == 409


@pytest.mark.parametrize("body", [{"name": "x" * 51}, {"name": "A", "capacity": -1}, {}])
async def test_invalid_location_is_rejected(client, worker, body):
    _, headers = worker
    assert (await client.post("/locations/", json=body, headers=headers)).status_code == 422


async def test_empty_location_name_is_rejected(client, worker):
    _, headers = worker
    assert (await client.post("/locations/", json={"name": ""}, headers=headers)).status_code == 422


async def test_creating_a_location_answers_201(client, worker):
    _, headers = worker
    assert (await client.post("/locations/", json={"name": "A"}, headers=headers)).status_code == 201


async def test_locations_need_a_token(client):
    assert (await client.get("/locations/")).status_code == 401
    assert (await client.post("/locations/", json={"name": "A"})).status_code == 401


# --- Pieces and locations ---

async def test_piece_can_be_received_into_a_location_and_moved(client, worker, receive):
    _, headers = worker
    a = await add_location(client, headers, "A")
    b = await add_location(client, headers, "B")
    (pipe,) = await receive(3000, location_id=a["id"])
    assert pipe["location"]["id"] == a["id"]

    moved = await client.patch(f"/stock-items/{pipe['id']}", json={"location_id": b["id"]}, headers=headers)

    assert moved.status_code == 200
    assert moved.json()["location"]["id"] == b["id"]


async def test_piece_can_be_taken_out_of_a_location(client, worker, receive):
    _, headers = worker
    a = await add_location(client, headers, "A")
    (pipe,) = await receive(3000, location_id=a["id"])
    moved = await client.patch(f"/stock-items/{pipe['id']}", json={"location_id": None}, headers=headers)
    assert moved.json()["location"] is None


async def test_unknown_location_is_404_and_changes_nothing(client, worker, material, receive):
    _, headers = worker
    response = await client.post(
        "/stock-items/",
        json={"material_id": material["id"], "length_mm": 3000, "location_id": 999},
        headers=headers,
    )
    assert response.status_code == 404
    assert (await client.get("/stock-items/", headers=headers)).json() == []

    (pipe,) = await receive(3000)
    response = await client.patch(f"/stock-items/{pipe['id']}", json={"location_id": 999}, headers=headers)
    assert response.status_code == 404


async def test_filter_pieces_by_location(client, worker, receive):
    _, headers = worker
    a = await add_location(client, headers, "A")
    in_a = await receive(3000, count=2, location_id=a["id"])
    await receive(3000)
    listed = (await client.get("/stock-items/", params={"location_id": a["id"]}, headers=headers)).json()
    assert [p["id"] for p in listed] == [p["id"] for p in in_a]
