"""More undo cases (item 5): refusals, parts shown as their whole action, the list, single goods and pieces."""
from sqlalchemy import select

from app.models.Alchemy_models import ActivityEvent, DocumentImport
from tests.spec_files import make_spec
from tests.test_assemblies import finish, line, make_product, plan
from tests.test_imports import confirm
from tests.test_undo import quantity, recent, statuses, undo


async def recent_with(client, headers, **params):
    return await client.get("/actions/recent", params=params, headers=headers)


# --- Refusals ---

async def test_an_undone_action_cannot_be_undone_twice(client, worker, receive):
    _, headers = worker
    await receive(6000)
    [action] = await recent(client, headers)
    assert (await undo(client, headers, action["event"]["id"])).status_code == 200
    response = await undo(client, headers, action["event"]["id"])
    assert response.status_code == 409
    assert (await client.get(f"/actions/{action['event']['id']}", headers=headers)).json()["state"] == "undone"


async def test_piece_numbers_only_for_a_receipt(client, worker, receive):
    _, headers = worker
    [pipe] = await receive(6000)
    await client.post("/cuts/", json={"source_item_id": pipe["id"], "pieces": [{"length_mm": 1000}]}, headers=headers)
    cut = (await recent(client, headers))[0]
    assert cut["event"]["action"] == "cut"
    assert (await undo(client, headers, cut["event"]["id"], item_ids=[pipe["id"]])).status_code == 422


async def test_unknown_action(client, worker):
    _, headers = worker
    assert (await undo(client, headers, 999999)).status_code == 404
    assert (await client.get("/actions/999999", headers=headers)).status_code == 404


async def test_undo_needs_a_login(client):
    assert (await client.get("/actions/recent")).status_code == 401
    assert (await client.post("/actions/1/undo")).status_code == 401


# --- The list of my actions ---

async def test_the_list_is_newest_first_and_can_be_shorter(client, worker, receive):
    _, headers = worker
    for length in (5000, 6000, 7000):
        await receive(length)
    lengths = [a["event"]["details"]["piece_length_mm"] for a in await recent(client, headers)]
    assert lengths == [7000, 6000, 5000]
    response = await recent_with(client, headers, limit=1)
    assert [a["event"]["details"]["piece_length_mm"] for a in response.json()] == [7000]
    assert (await recent_with(client, headers, limit=0)).status_code == 422
    assert (await recent_with(client, headers, limit=51)).status_code == 422


async def test_parts_are_not_listed_on_their_own(client, worker, material, receive, sessions):
    _, headers = worker
    await receive(6000)
    motor = await make_product(client, headers)
    planned = await plan(client, headers, [line(material, (2000, 1, True))], [{"product_id": motor["id"], "quantity": 1}])
    assert (await finish(client, headers, planned)).status_code == 201
    assert (await confirm(client, headers, make_spec([["S-1", "GR90", "Шина", "213", "6", "м", 6]]))).status_code == 201

    actions = [a["event"]["action"] for a in await recent(client, headers)]
    # The assembly's cut and goods and the document's rows are inside their actions
    assert actions.count("cut") == 0 and actions.count("product_issue") == 0
    assert actions.count("assemble") == 1 and actions.count("import") == 1
    # Creating the product with a quantity is the worker's own action
    assert "product_receive" in actions


async def test_a_part_opens_as_its_whole_action(client, worker, material, receive, sessions):
    _, headers = worker
    await receive(6000)
    planned = await plan(client, headers, [line(material, (2000, 1, True))])
    assert (await finish(client, headers, planned)).status_code == 201
    async with sessions() as db:
        cut_event = (await db.execute(select(ActivityEvent).where(ActivityEvent.action == "cut"))).scalar_one()
    view = (await client.get(f"/actions/{cut_event.id}", headers=headers)).json()
    assert view["event"]["action"] == "assemble"
    assert [p["event"]["id"] for p in view["parts"]] == [cut_event.id]


async def test_a_missing_pipe_is_not_an_action_to_undo(client, worker, material, receive):
    _, headers = worker
    missing, source = (await receive(3000))[0], (await receive(4000))[0]
    body = {"cuts": [{"source_item_id": source["id"], "pieces": [{"length_mm": 1000}]}], "missing_item_ids": [missing["id"]]}
    assert (await client.post("/cuts/batch", json=body, headers=headers)).status_code == 201
    assert "missing" not in [a["event"]["action"] for a in await recent(client, headers)]


# --- Single goods and pieces ---

async def test_undo_a_new_product_keeps_it_with_none_left(client, worker):
    _, headers = worker
    product = await make_product(client, headers, name="Пульт 4", quantity=6)
    [action] = [a for a in await recent(client, headers) if a["event"]["action"] == "product_receive"]
    assert (await undo(client, headers, action["event"]["id"])).status_code == 200
    # The product stays in the list: next time it is restocked by choosing it
    assert await quantity(client, headers, product["id"]) == 0


async def test_undo_a_piece_marked_used(client, worker, receive):
    _, headers = worker
    [pipe] = await receive(6000)
    # Only a piece reserved for an order can be marked used
    order = (await client.post("/orders/", json={"customer_name": "X", "number": "U-1"}, headers=headers)).json()
    assign = await client.post(f"/stock-items/{pipe['id']}/assign", json={"order_id": order["id"]}, headers=headers)
    assert assign.status_code == 200, assign.text
    assert (await client.post(f"/stock-items/{pipe['id']}/use", headers=headers)).status_code == 200
    used = (await recent(client, headers))[0]
    assert used["event"]["action"] == "use"
    assert (await undo(client, headers, used["event"]["id"])).status_code == 200
    # Back to what it was before: reserved for its order
    assert await statuses(client, headers, [pipe["id"]]) == {pipe["id"]: "reserved"}


async def test_document_rows_one_at_a_time(client, worker, sessions):
    _, headers = worker
    data = make_spec([
        ["S-1", "GR90", "Шина направляющая", "213", "6", "м", 12],
        ["M-1", "AM2", "Привод", "-", "-", "шт", 3],
    ])
    assert (await confirm(client, headers, data)).status_code == 201
    [document] = await recent(client, headers)
    pipes_row, goods_row = document["parts"]

    response = await undo(client, headers, goods_row["event"]["id"])
    assert response.status_code == 200, response.text
    assert response.json()["event"]["id"] == document["event"]["id"]  # shown as the whole document
    assert response.json()["state"] == "partly_undone"
    async with sessions() as db:
        # Not all rows undone: the document still counts, the same file is refused
        assert (await db.execute(select(DocumentImport.cancelled_at))).scalar_one() is None
    assert (await confirm(client, headers, data)).status_code == 409

    assert (await undo(client, headers, pipes_row["event"]["id"])).json()["state"] == "undone"
    assert (await confirm(client, headers, data)).status_code == 201
