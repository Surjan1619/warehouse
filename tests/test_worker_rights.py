"""Item 9: a worker can do only what is theirs to do (TODO 5.1-5.3).

Deleting materials and products and editing materials is for the admin.
Adding materials, places and new products stays open to workers. Cancelling a
cut and correcting a length follow the rule of undo: a worker only their own
of today, the admin anything.
"""
from datetime import datetime, timedelta

from sqlalchemy import update

from app.models.Alchemy_models import CutOperation, StockItem
from app.repo.activity import day_start, may_change


async def cut(client, headers, item_id, *lengths):
    pieces = [{"length_mm": length} for length in lengths]
    response = await client.post("/cuts/", json={"source_item_id": item_id, "pieces": pieces}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def backdate(sessions, model, row_id):
    """Move a row to one minute before today's local midnight."""
    async with sessions() as db:
        await db.execute(update(model).where(model.id == row_id).values(created_at=day_start() - timedelta(minutes=1)))
        await db.commit()


async def set_length(client, headers, item_id, length_mm):
    return await client.patch(f"/stock-items/{item_id}", json={"length_mm": length_mm}, headers=headers)


# --- Catalog: workers add, the admin deletes and edits ---

async def test_worker_adds_but_does_not_delete_or_edit_materials(client, admin, worker):
    _, admin_headers = admin
    _, headers = worker
    response = await client.post("/materials/", json={"name": "Профиль 60"}, headers=headers)
    assert response.status_code == 201, response.text
    material_id = response.json()["id"]
    assert (await client.post("/locations/", json={"name": "Стеллаж 9"}, headers=headers)).status_code == 201

    assert (await client.patch(f"/materials/{material_id}", json={"kerf_mm": 3}, headers=headers)).status_code == 403
    assert (await client.delete(f"/materials/{material_id}", headers=headers)).status_code == 403
    # Still there, unchanged
    [kept] = [m for m in (await client.get("/materials/", headers=headers)).json() if m["id"] == material_id]
    assert kept["kerf_mm"] == 0

    assert (await client.patch(f"/materials/{material_id}", json={"kerf_mm": 3}, headers=admin_headers)).status_code == 200
    assert (await client.delete(f"/materials/{material_id}", headers=admin_headers)).status_code == 200


async def test_worker_creates_products_but_does_not_delete_them(client, admin, worker):
    _, admin_headers = admin
    _, headers = worker
    response = await client.post("/products/", json={"name": "Пульт", "quantity": 0}, headers=headers)
    assert response.status_code == 200, response.text
    product_id = response.json()["id"]

    assert (await client.delete(f"/products/{product_id}", headers=headers)).status_code == 403
    assert any(p["id"] == product_id for p in (await client.get("/products/", headers=headers)).json())
    assert (await client.delete(f"/products/{product_id}", headers=admin_headers)).status_code == 200


async def test_worker_still_cannot_touch_product_types(client, worker):
    _, headers = worker
    assert (await client.post("/products/types", json={"name": "Моторы"}, headers=headers)).status_code == 403


# --- Correcting a length: own receipt of today ---

async def test_worker_corrects_the_length_of_own_piece_of_today(client, worker, receive):
    _, headers = worker
    [pipe] = await receive(6000)
    response = await set_length(client, headers, pipe["id"], 5990)
    assert response.status_code == 200, response.text
    assert response.json()["length_mm"] == 5990


async def test_worker_cannot_correct_someone_elses_piece(client, make_user, receive):
    _, other_headers = await make_user("other")
    [pipe] = await receive(6000)
    response = await set_length(client, other_headers, pipe["id"], 5990)
    assert response.status_code == 403
    # Moving it or writing a note is still open to anyone
    response = await client.patch(f"/stock-items/{pipe['id']}", json={"note": "у стены"}, headers=other_headers)
    assert response.status_code == 200, response.text


async def test_yesterdays_piece_is_for_the_admin(client, sessions, admin, worker, receive):
    _, admin_headers = admin
    _, headers = worker
    [pipe] = await receive(6000)
    await backdate(sessions, StockItem, pipe["id"])
    assert (await set_length(client, headers, pipe["id"], 5990)).status_code == 403
    response = await set_length(client, admin_headers, pipe["id"], 5990)
    assert response.status_code == 200, response.text


async def test_refused_length_changes_nothing(client, make_user, receive):
    _, other_headers = await make_user("other")
    [pipe] = await receive(6000)
    await set_length(client, other_headers, pipe["id"], 10)
    item = (await client.get(f"/stock-items/{pipe['id']}", headers=other_headers)).json()
    assert item["length_mm"] == 6000


# --- Cancelling a cut: own cut of today ---

async def test_worker_cancels_own_cut_of_today(client, worker, receive):
    _, headers = worker
    [pipe] = await receive(6000)
    operation = await cut(client, headers, pipe["id"], 2000)
    response = await client.post(f"/cuts/{operation['id']}/cancel", headers=headers)
    assert response.status_code == 200, response.text


async def test_worker_cannot_cancel_someone_elses_cut(client, make_user, worker, receive):
    _, headers = worker
    _, other_headers = await make_user("other")
    [pipe] = await receive(6000)
    operation = await cut(client, headers, pipe["id"], 2000)
    assert (await client.post(f"/cuts/{operation['id']}/cancel", headers=other_headers)).status_code == 403
    # Nothing changed: the source is still cut
    assert (await client.get(f"/stock-items/{pipe['id']}", headers=headers)).json()["status"] == "cut"


async def test_yesterdays_cut_is_for_the_admin(client, sessions, admin, worker, receive):
    _, admin_headers = admin
    _, headers = worker
    [pipe] = await receive(6000)
    operation = await cut(client, headers, pipe["id"], 2000)
    await backdate(sessions, CutOperation, operation["id"])
    assert (await client.post(f"/cuts/{operation['id']}/cancel", headers=headers)).status_code == 403
    response = await client.post(f"/cuts/{operation['id']}/cancel", headers=admin_headers)
    assert response.status_code == 200, response.text


async def test_missing_cut_is_still_404_for_a_worker(client, worker):
    _, headers = worker
    assert (await client.post("/cuts/999/cancel", headers=headers)).status_code == 404


# --- What the site needs to hide the buttons ---

async def test_lists_say_who_made_the_standing_cut(client, worker, material, receive):
    user, headers = worker
    [pipe, whole] = await receive(6000, count=2)
    operation = await cut(client, headers, pipe["id"], 2000)

    page = (await client.get("/stock-items/page", params={"material_id": material["id"]}, headers=headers)).json()
    items = {item["id"]: item for item in page["items"]}
    assert items[pipe["id"]]["cut_by_id"] == user.id
    assert items[pipe["id"]]["cut_at"] is not None
    assert items[whole["id"]]["cut_by_id"] is None
    assert items[whole["id"]]["cut_at"] is None

    listed = (await client.get("/stock-items/", params={"material_id": material["id"]}, headers=headers)).json()
    assert next(item for item in listed if item["id"] == pipe["id"])["cut_by_id"] == user.id

    # A cancelled cut no longer counts
    assert (await client.post(f"/cuts/{operation['id']}/cancel", headers=headers)).status_code == 200
    listed = (await client.get("/stock-items/", params={"material_id": material["id"]}, headers=headers)).json()
    assert next(item for item in listed if item["id"] == pipe["id"])["cut_by_id"] is None


def test_may_change_follows_the_undo_rule():
    today = day_start() + timedelta(hours=1)
    yesterday = day_start() - timedelta(seconds=1)
    assert may_change(1, today, 1, False)
    assert not may_change(2, today, 1, False)
    assert not may_change(1, yesterday, 1, False)
    assert not may_change(None, today, 1, False)
    assert may_change(2, yesterday, 1, True)
    assert may_change(None, datetime(2000, 1, 1), 1, True)
