"""Undo of a worker's own actions: whole, or one part at a time (app/repo/undo.py)."""
from datetime import timedelta

from sqlalchemy import select, update

from app.models.Alchemy_models import ActivityEvent, DocumentImport, Movement, Product, StockItem
from app.repo.undo import day_start
from tests.spec_files import make_spec
from tests.test_assemblies import finish, line, make_product, plan
from tests.test_imports import confirm


async def recent(client, headers) -> list[dict]:
    response = await client.get("/actions/recent", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def undo(client, headers, event_id, item_ids=None):
    body = {"item_ids": item_ids} if item_ids is not None else None
    return await client.post(f"/actions/{event_id}/undo", json=body, headers=headers)


async def statuses(client, headers, ids) -> dict:
    return {i: (await client.get(f"/stock-items/{i}", headers=headers)).json()["status"] for i in ids}


async def quantity(client, headers, product_id) -> int:
    products = (await client.get("/products/", headers=headers)).json()
    return next(p for p in products if p["id"] == product_id)["quantity"]


async def undo_entries(sessions) -> list[ActivityEvent]:
    async with sessions() as db:
        result = await db.execute(select(ActivityEvent).where(ActivityEvent.action == "undo").order_by(ActivityEvent.id))
        return list(result.scalars().all())


# --- Receipt of pieces ---

async def test_receipt_shows_its_pieces_and_undoes_one_at_a_time(client, worker, receive, sessions):
    _, headers = worker
    pieces = await receive(6000, count=3)
    ids = [p["id"] for p in pieces]

    [action] = await recent(client, headers)
    assert action["event"]["action"] == "receive"
    assert action["state"] == "done" and action["blocked"] is None
    assert [part["item"]["code"] for part in action["parts"]] == [p["code"] for p in pieces]

    # One piece was entered by mistake: only it goes
    response = await undo(client, headers, action["event"]["id"], item_ids=[ids[1]])
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "partly_undone"
    assert [part["undone"] for part in response.json()["parts"]] == [False, True, False]
    assert await statuses(client, headers, ids) == {ids[0]: "in_stock", ids[1]: "cancelled", ids[2]: "in_stock"}

    # Then the rest
    response = await undo(client, headers, action["event"]["id"])
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "undone"
    assert response.json()["event"]["undone_by"]["username"] == "worker"
    assert set((await statuses(client, headers, ids)).values()) == {"cancelled"}

    entries = await undo_entries(sessions)
    assert [(e.quantity, e.details["item_ids"]) for e in entries] == [(1, [ids[1]]), (2, [ids[0], ids[2]])]
    assert all(e.details["event_id"] == action["event"]["id"] for e in entries)

    # Undone twice: refused
    assert (await undo(client, headers, action["event"]["id"])).status_code == 409


async def test_a_piece_cut_since_stops_the_receipt(client, worker, receive):
    _, headers = worker
    pieces = await receive(6000, count=2)
    cut = await client.post(
        "/cuts/", json={"source_item_id": pieces[0]["id"], "pieces": [{"length_mm": 2000}]}, headers=headers
    )
    assert cut.status_code == 201

    receipt = next(a for a in await recent(client, headers) if a["event"]["action"] == "receive")
    assert receipt["blocked"] == {"code": "pieces_changed", "items": [pieces[0]["code"]], "left": None}
    assert [part["blocked"] is None for part in receipt["parts"]] == [False, True]
    assert (await undo(client, headers, receipt["event"]["id"])).status_code == 409
    # The other piece can still go on its own
    assert (await undo(client, headers, receipt["event"]["id"], item_ids=[pieces[1]["id"]])).status_code == 200


async def test_pieces_of_another_receipt_are_refused(client, worker, receive):
    _, headers = worker
    first = await receive(6000, count=2)
    await receive(5000, count=2)
    newest = (await recent(client, headers))[0]
    assert (await undo(client, headers, newest["event"]["id"], item_ids=[first[0]["id"]])).status_code == 422


# --- Cut ---

async def test_undo_a_cut(client, worker, receive, sessions):
    _, headers = worker
    [pipe] = await receive(6000)
    cut = (await client.post(
        "/cuts/", json={"source_item_id": pipe["id"], "pieces": [{"length_mm": 2000, "used": True}, {"length_mm": 3900}]},
        headers=headers,
    )).json()

    actions = await recent(client, headers)
    # The use and scrap entries of the cut are not separate actions
    assert [a["event"]["action"] for a in actions] == ["cut", "receive"]
    assert actions[1]["blocked"]["code"] == "pieces_changed"

    response = await undo(client, headers, actions[0]["event"]["id"])
    assert response.status_code == 200, response.text
    assert (await statuses(client, headers, [pipe["id"]]))[pipe["id"]] == "in_stock"
    assert set((await statuses(client, headers, [r["id"] for r in cut["results"]])).values()) == {"cancelled"}

    async with sessions() as db:
        result = await db.execute(select(ActivityEvent).where(ActivityEvent.cut_operation_id == cut["id"]))
        by_action = {e.action: e for e in result.scalars().all()}
    assert by_action["cut"].undone_at is not None and by_action["use"].undone_at is not None
    assert by_action["undo"].details["of"] == "cut"
    # Now the receipt can be undone
    assert (await recent(client, headers))[1]["blocked"] is None


async def test_cancelling_a_cut_the_old_way_marks_the_journal(client, worker, receive, sessions):
    _, headers = worker
    [pipe] = await receive(6000)
    cut = (await client.post("/cuts/", json={"source_item_id": pipe["id"], "pieces": [{"length_mm": 2000}]}, headers=headers)).json()
    assert (await client.post(f"/cuts/{cut['id']}/cancel", headers=headers)).status_code == 200
    assert (await recent(client, headers))[0]["state"] == "undone"
    assert len(await undo_entries(sessions)) == 1


async def test_a_cut_whose_piece_was_cut_again(client, worker, receive):
    _, headers = worker
    [pipe] = await receive(6000)
    first = (await client.post("/cuts/", json={"source_item_id": pipe["id"], "pieces": [{"length_mm": 4000}]}, headers=headers)).json()
    piece = next(r for r in first["results"] if r["length_mm"] == 4000)
    await client.post("/cuts/", json={"source_item_id": piece["id"], "pieces": [{"length_mm": 1000}]}, headers=headers)

    older = (await recent(client, headers))[1]
    assert older["blocked"] == {"code": "cut_further", "items": [piece["code"]], "left": None}
    assert (await undo(client, headers, older["event"]["id"])).status_code == 409


# --- Piece goods ---

async def test_undo_goods_in_and_out(client, worker, sessions):
    _, headers = worker
    motor = await make_product(client, headers, quantity=5)
    await client.post(f"/products/{motor['id']}/receive", json={"quantity": 3}, headers=headers)
    await client.post(f"/products/{motor['id']}/issue", json={"quantity": 2}, headers=headers)
    assert await quantity(client, headers, motor["id"]) == 6

    issue, receipt = [a for a in await recent(client, headers) if a["event"]["action"].startswith("product_")][:2]
    assert (issue["event"]["action"], receipt["event"]["action"]) == ("product_issue", "product_receive")

    assert (await undo(client, headers, issue["event"]["id"])).status_code == 200
    assert await quantity(client, headers, motor["id"]) == 8
    assert (await undo(client, headers, receipt["event"]["id"])).status_code == 200
    assert await quantity(client, headers, motor["id"]) == 5

    async with sessions() as db:
        moves = (await db.execute(
            select(Movement.quantity_changed).where(Movement.change_type == "undo").order_by(Movement.id)
        )).scalars().all()
    assert moves == [2, -3]


async def test_goods_given_out_since_cannot_be_unreceived(client, worker):
    _, headers = worker
    motor = await make_product(client, headers, quantity=0)
    await client.post(f"/products/{motor['id']}/receive", json={"quantity": 3}, headers=headers)
    await client.post(f"/products/{motor['id']}/issue", json={"quantity": 2}, headers=headers)

    receipt = next(a for a in await recent(client, headers) if a["event"]["action"] == "product_receive" and a["event"]["quantity"] == 3)
    assert receipt["blocked"] == {"code": "not_enough", "items": [], "left": 1}
    assert (await undo(client, headers, receipt["event"]["id"])).status_code == 409
    assert await quantity(client, headers, motor["id"]) == 1


# --- Scrap ---

async def test_undo_a_piece_written_off(client, worker, receive):
    _, headers = worker
    [pipe] = await receive(6000)
    await client.post(f"/stock-items/{pipe['id']}/scrap", headers=headers)
    scrap = (await recent(client, headers))[0]
    assert scrap["event"]["action"] == "scrap"
    assert (await undo(client, headers, scrap["event"]["id"])).status_code == 200
    assert (await statuses(client, headers, [pipe["id"]]))[pipe["id"]] == "in_stock"


# --- Assembly ---

async def test_assembly_parts_one_at_a_time_then_the_rest(client, worker, material, receive):
    _, headers = worker
    [pipe] = await receive(6000)
    motor = await make_product(client, headers, quantity=5)
    remote = await make_product(client, headers, name="Пульт", quantity=10)
    goods = [{"product_id": motor["id"], "quantity": 1}, {"product_id": remote["id"], "quantity": 2}]
    planned = await plan(client, headers, materials=[line(material, (2000, 1, True))], products=goods)
    response = await finish(client, headers, planned, products=goods)
    assert response.status_code == 201, response.text

    assembly = (await recent(client, headers))[0]
    assert assembly["event"]["action"] == "assemble"
    assert [p["event"]["action"] for p in assembly["parts"]] == ["cut", "product_issue", "product_issue"]
    assert all(p["blocked"] is None for p in assembly["parts"])

    # The remote was not taken after all: only it comes back
    remote_part = next(p for p in assembly["parts"] if p["event"]["product"] and p["event"]["product"]["id"] == remote["id"])
    response = await undo(client, headers, remote_part["event"]["id"])
    assert response.status_code == 200, response.text
    assert response.json()["event"]["action"] == "assemble"
    assert response.json()["state"] == "partly_undone"
    assert await quantity(client, headers, remote["id"]) == 10
    assert await quantity(client, headers, motor["id"]) == 4
    assert (await statuses(client, headers, [pipe["id"]]))[pipe["id"]] == "cut"

    # Then the whole assembly: what is left of it
    response = await undo(client, headers, assembly["event"]["id"])
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "undone"
    assert all(p["undone"] for p in response.json()["parts"])
    assert await quantity(client, headers, motor["id"]) == 5
    assert (await statuses(client, headers, [pipe["id"]]))[pipe["id"]] == "in_stock"


async def test_last_part_closes_the_assembly(client, worker):
    _, headers = worker
    motor = await make_product(client, headers, quantity=5)
    await finish(client, headers, products=[{"product_id": motor["id"], "quantity": 1}])
    [assembly] = [a for a in await recent(client, headers) if a["event"]["action"] == "assemble"]
    assert (await undo(client, headers, assembly["parts"][0]["event"]["id"])).json()["state"] == "undone"


async def test_a_blocked_part_leaves_the_others_undoable(client, worker, material, receive):
    _, headers = worker
    await receive(6000)
    motor = await make_product(client, headers, quantity=5)
    goods = [{"product_id": motor["id"], "quantity": 1}]
    planned = await plan(client, headers, materials=[line(material, (2000, 1, False))], products=goods)
    assert (await finish(client, headers, planned, products=goods)).status_code == 201

    assembly = next(a for a in await recent(client, headers) if a["event"]["action"] == "assemble")
    cut_part = assembly["parts"][0]
    cut = (await client.get(f"/cuts/{cut_part['event']['cut_operation_id']}", headers=headers)).json()
    piece = next(r for r in cut["results"] if r["length_mm"] == 2000)
    await client.post("/cuts/", json={"source_item_id": piece["id"], "pieces": [{"length_mm": 500}]}, headers=headers)

    assembly = next(a for a in await recent(client, headers) if a["event"]["action"] == "assemble")
    assert assembly["blocked"]["code"] == "parts_blocked"
    assert assembly["parts"][0]["blocked"]["code"] == "cut_further"
    assert assembly["parts"][1]["blocked"] is None
    assert (await undo(client, headers, assembly["event"]["id"])).status_code == 409
    assert (await undo(client, headers, assembly["parts"][1]["event"]["id"])).status_code == 200


# --- Document ---

async def test_undo_a_document_and_import_it_again(client, worker, sessions):
    _, headers = worker
    data = make_spec([
        ["S-1", "GR90", "Шина направляющая", "213", "6", "м", 12],
        ["M-1", "AM2", "Привод", "-", "-", "шт", 3],
    ])
    assert (await confirm(client, headers, data)).status_code == 201

    [document] = await recent(client, headers)
    assert document["event"]["action"] == "import"
    assert [p["event"]["action"] for p in document["parts"]] == ["receive", "product_receive"]

    response = await undo(client, headers, document["event"]["id"])
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "undone"
    async with sessions() as db:
        assert set((await db.execute(select(StockItem.status))).scalars().all()) == {"cancelled"}
        assert (await db.execute(select(Product.quantity))).scalar_one() == 0
        assert (await db.execute(select(DocumentImport.cancelled_at))).scalar_one() is not None

    # The document was undone, so it may be put into stock again
    assert (await confirm(client, headers, data)).status_code == 201
    assert (await confirm(client, headers, data)).status_code == 409


# --- Who may undo what ---

async def test_a_worker_undoes_only_own_actions_of_today(client, worker, admin, make_user, receive, sessions):
    _, headers = worker
    _, other_headers = await make_user("other")
    _, admin_headers = admin
    await receive(6000)
    [action] = await recent(client, headers)
    event_id = action["event"]["id"]

    # Someone else's: not listed, and refused
    assert await recent(client, other_headers) == []
    assert (await undo(client, other_headers, event_id)).status_code == 403
    assert (await client.get(f"/actions/{event_id}", headers=other_headers)).json()["blocked"]["code"] == "not_yours"

    # Yesterday's: refused for the worker, allowed for the administrator
    async with sessions() as db:
        await db.execute(
            update(ActivityEvent).where(ActivityEvent.id == event_id).values(created_at=day_start() - timedelta(minutes=1))
        )
        await db.commit()
    assert await recent(client, headers) == []
    assert (await undo(client, headers, event_id)).status_code == 403
    assert (await client.get(f"/actions/{event_id}", headers=headers)).json()["blocked"]["code"] == "not_today"
    response = await undo(client, admin_headers, event_id)
    assert response.status_code == 200, response.text
    assert response.json()["event"]["undone_by"]["username"] == "admin"


async def test_journal_shows_the_undo(client, worker, admin, receive):
    _, headers = worker
    _, admin_headers = admin
    await receive(6000)
    [action] = await recent(client, headers)
    await undo(client, headers, action["event"]["id"])

    journal = (await client.get("/activity/", headers=admin_headers)).json()["items"]
    assert journal[0]["action"] == "undo" and journal[0]["details"]["of"] == "receive"
    assert journal[1]["undone_at"].endswith("+00:00")
    assert journal[1]["undone_by"]["username"] == "worker"


def test_day_starts_at_local_midnight():
    from datetime import datetime
    # 21:30 UTC is 01:30 the next day in UTC+4: the day began at 20:00 UTC
    assert day_start(datetime(2026, 12, 15, 21, 30)) == datetime(2026, 12, 15, 20, 0)
    assert day_start(datetime(2026, 12, 15, 19, 59)) == datetime(2026, 12, 14, 20, 0)
