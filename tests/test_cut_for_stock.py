"""Cutting for stock: the batch cut journals the stock items the worker did not find in place."""
from sqlalchemy import select

from app.models.Alchemy_models import ActivityEvent
from tests.test_assemblies import items, line


async def missing_events(sessions):
    async with sessions() as db:
        result = await db.execute(select(ActivityEvent).where(ActivityEvent.action == "missing"))
        return result.scalars().all()


async def test_batch_cut_journals_missing_items_and_leaves_them_alone(client, worker, material, receive, sessions):
    user, headers = worker
    missing, source = (await receive(3000))[0], (await receive(4000))[0]
    body = {
        "cuts": [{"source_item_id": source["id"], "pieces": [{"length_mm": 1000}, {"length_mm": 1000}]}],
        "missing_item_ids": [missing["id"], missing["id"]],
    }
    response = await client.post("/cuts/batch", json=body, headers=headers)
    assert response.status_code == 201, response.text
    # Every piece goes back to stock
    assert [r["status"] for r in response.json()[0]["results"]] == ["in_stock", "in_stock", "in_stock"]

    stock = await items(client, headers, material["id"])
    assert stock[missing["id"]]["status"] == "in_stock"
    assert stock[missing["id"]]["length_mm"] == 3000

    events = await missing_events(sessions)
    assert len(events) == 1  # once, though sent twice
    event = events[0]
    assert (event.stock_item_id, event.material_id, event.user_id) == (missing["id"], material["id"], user.id)
    # Not from an assembly: no assembly number in the entry
    assert event.details == {"code": missing["code"], "status": "in_stock"}


async def test_batch_cut_without_missing_items_journals_none(client, worker, receive, sessions):
    _, headers = worker
    source = (await receive(4000))[0]
    body = {"cuts": [{"source_item_id": source["id"], "pieces": [{"length_mm": 1000}]}]}
    assert (await client.post("/cuts/batch", json=body, headers=headers)).status_code == 201
    assert await missing_events(sessions) == []


async def test_an_item_cannot_be_missing_and_cut_in_the_same_batch(client, worker, material, receive, sessions):
    _, headers = worker
    source = (await receive(4000))[0]
    body = {
        "cuts": [{"source_item_id": source["id"], "pieces": [{"length_mm": 1000}]}],
        "missing_item_ids": [source["id"]],
    }
    response = await client.post("/cuts/batch", json=body, headers=headers)
    assert response.status_code == 422
    # Nothing is saved: the cut is rolled back with the refused journal entry
    assert (await items(client, headers, material["id"]))[source["id"]]["status"] == "in_stock"
    assert await missing_events(sessions) == []


async def test_unknown_missing_item_rolls_the_cut_back(client, worker, material, receive):
    _, headers = worker
    source = (await receive(4000))[0]
    body = {
        "cuts": [{"source_item_id": source["id"], "pieces": [{"length_mm": 1000}]}],
        "missing_item_ids": [999999],
    }
    assert (await client.post("/cuts/batch", json=body, headers=headers)).status_code == 404
    assert (await items(client, headers, material["id"]))[source["id"]]["status"] == "in_stock"


# --- A piece for stock that is the whole pipe is not a cut ---
async def stock_plan(client, headers, material, *pieces):
    """The plan of the cut-for-stock page: `pieces` are (length, quantity, used)."""
    body = {"materials": [line(material, *pieces)]}
    response = await client.post("/assemblies/plan", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["materials"][0]


async def test_a_pipe_of_the_same_length_is_not_cut_for_stock(client, worker, material, receive):
    _, headers = worker
    same, long_ = (await receive(1500))[0], (await receive(7000))[0]
    planned = await stock_plan(client, headers, material, (1500, 1, False))
    assert [c["item"]["id"] for c in planned["cuts"]] == [long_["id"]]
    assert planned["cuts"][0]["remainder_mm"] == 5500
    assert [i["id"] for i in planned["same_length_items"]] == [same["id"]]
    # Nor is it offered by hand
    assert same["id"] not in [i["id"] for i in planned["free_items"]]


async def test_only_pipes_of_the_same_length_leave_the_piece_unplaced(client, worker, material, receive):
    _, headers = worker
    same = (await receive(1500))[0]
    planned = await stock_plan(client, headers, material, (1500, 1, False))
    assert planned["cuts"] == []
    assert [p["length_mm"] for p in planned["unplaced"]] == [1500]
    assert [i["code"] for i in planned["same_length_items"]] == [same["code"]]


async def test_a_piece_for_the_assembly_still_takes_the_whole_pipe(client, worker, material, receive):
    _, headers = worker
    same = (await receive(1500))[0]
    await receive(7000)
    planned = await stock_plan(client, headers, material, (1500, 1, True))
    assert [c["item"]["id"] for c in planned["cuts"]] == [same["id"]]
    assert planned["same_length_items"] == []


async def test_two_pieces_for_stock_from_one_pipe_are_a_real_cut(client, worker, material, receive):
    _, headers = worker
    pipe = (await receive(3000))[0]
    planned = await stock_plan(client, headers, material, (1500, 2, False))
    assert [c["item"]["id"] for c in planned["cuts"]] == [pipe["id"]]
    assert planned["same_length_items"] == []


async def test_the_layout_endpoint_skips_it_too(client, worker, material, receive):
    _, headers = worker
    same, long_ = (await receive(2000))[0], (await receive(6000))[0]
    body = {"material_id": material["id"], "pieces": [{"length_mm": 2000}, {"length_mm": 1000}]}
    response = await client.post("/cuts/plan", json=body, headers=headers)
    assert response.status_code == 200, response.text
    planned = response.json()
    assert [c["item"]["id"] for c in planned["cuts"]] == [long_["id"]]
    assert [i["id"] for i in planned["same_length_items"]] == [same["id"]]


async def test_the_api_still_accepts_pieces_used_right_away(client, worker, material, receive):
    # The site sends only pieces for stock; the API itself is unchanged (CLAUDE.md, "Один способ резать")
    _, headers = worker
    source = (await receive(4000))[0]
    body = {"cuts": [{"source_item_id": source["id"], "pieces": [{"length_mm": 1000, "used": True}]}]}
    response = await client.post("/cuts/batch", json=body, headers=headers)
    assert response.status_code == 201, response.text
    assert [r["status"] for r in response.json()[0]["results"]] == ["used", "in_stock"]


async def test_a_pipe_chosen_by_hand_is_still_not_renumbered(client, worker, material, receive):
    _, headers = worker
    same, long_ = (await receive(1500))[0], (await receive(7000))[0]
    body = {"materials": [line(material, (1500, 1, False))], "prefer_item_ids": [same["id"]]}
    planned = (await client.post("/assemblies/plan", json=body, headers=headers)).json()["materials"][0]
    assert [c["item"]["id"] for c in planned["cuts"]] == [long_["id"]]
    assert [i["id"] for i in planned["same_length_items"]] == [same["id"]]


async def test_a_pipe_longer_by_a_little_is_a_real_cut(client, worker, material, receive):
    _, headers = worker
    pipe = (await receive(1501))[0]
    planned = await stock_plan(client, headers, material, (1500, 1, False))
    assert [c["item"]["id"] for c in planned["cuts"]] == [pipe["id"]]
    assert planned["same_length_items"] == []
