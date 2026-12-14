"""Assemblies: the worker replaces a stock item that is not in place, and the missing one is journalled."""
from sqlalchemy import select

from app.models.Alchemy_models import ActivityEvent
from tests.test_assemblies import finish, items, key, line


async def plan(client, headers, materials, **choice):
    response = await client.post("/assemblies/plan", json={"materials": materials, **choice}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def sources(planned):
    return [cut["item"]["id"] for m in planned["materials"] for cut in m["cuts"]]


async def test_plan_lists_free_items_shortest_first(client, worker, material, receive):
    _, headers = worker
    long_, short, middle = (await receive(6000))[0], (await receive(2000))[0], (await receive(4000))[0]
    planned = await plan(client, headers, [line(material, (1500, 1, True))])
    assert [i["id"] for i in planned["materials"][0]["free_items"]] == [short["id"], middle["id"], long_["id"]]


async def test_excluded_item_is_not_cut_and_next_best_is_taken(client, worker, material, receive):
    _, headers = worker
    best, next_best = (await receive(3000))[0], (await receive(4000))[0]
    await receive(6000)
    request = [line(material, (3000, 1, True))]  # an exact fit
    assert sources(await plan(client, headers, request)) == [best["id"]]

    planned = await plan(client, headers, request, exclude_item_ids=[best["id"]])
    assert sources(planned) == [next_best["id"]]
    # The missing one is not offered as a replacement either
    assert best["id"] not in [i["id"] for i in planned["materials"][0]["free_items"]]


async def test_excluding_every_item_leaves_pieces_unplaced(client, worker, material, receive):
    _, headers = worker
    only = (await receive(3000))[0]
    planned = await plan(client, headers, [line(material, (1000, 1, True))], exclude_item_ids=[only["id"]])
    assert planned["materials"][0]["cuts"] == []
    assert len(planned["materials"][0]["unplaced"]) == 1
    assert planned["ok"] is False


async def test_preferred_item_is_cut_even_if_not_the_most_economical(client, worker, material, receive):
    _, headers = worker
    await receive(3000)
    chosen = (await receive(6000))[0]
    planned = await plan(client, headers, [line(material, (2500, 1, True))], prefer_item_ids=[chosen["id"]])
    assert sources(planned) == [chosen["id"]]
    assert planned["materials"][0]["cuts"][0]["remainder_mm"] == 3500


async def test_pieces_that_do_not_fit_the_preferred_item_go_elsewhere(client, worker, material, receive):
    _, headers = worker
    other = (await receive(5000))[0]
    chosen = (await receive(3000))[0]
    planned = await plan(client, headers, [line(material, (2500, 1, True), (2000, 1, True))], prefer_item_ids=[chosen["id"]])
    cuts = {cut["item"]["id"]: [p["length_mm"] for p in cut["pieces"]] for cut in planned["materials"][0]["cuts"]}
    assert cuts == {chosen["id"]: [2500], other["id"]: [2000]}
    assert planned["ok"] is True


async def test_a_too_short_preferred_item_is_left_alone(client, worker, material, receive):
    _, headers = worker
    usual = (await receive(4000))[0]
    short = (await receive(1000))[0]
    planned = await plan(client, headers, [line(material, (3000, 1, True))], prefer_item_ids=[short["id"]])
    assert sources(planned) == [usual["id"]]


async def test_excluded_wins_over_preferred(client, worker, material, receive):
    _, headers = worker
    item, other = (await receive(3000))[0], (await receive(3000))[0]
    planned = await plan(
        client, headers, [line(material, (1000, 1, True))], exclude_item_ids=[item["id"]], prefer_item_ids=[item["id"]]
    )
    assert sources(planned) == [other["id"]]


async def test_missing_items_are_journalled_and_not_changed(client, worker, material, receive, sessions):
    user, headers = worker
    missing, used = (await receive(3000))[0], (await receive(4000))[0]
    planned = await plan(client, headers, [line(material, (2000, 1, True))], exclude_item_ids=[missing["id"]])
    response = await finish(client, headers, planned, name="Ворота", missing_item_ids=[missing["id"], missing["id"]])
    assert response.status_code == 201, response.text
    assembly_id = response.json()["id"]

    stock = await items(client, headers, material["id"])
    assert stock[missing["id"]]["status"] == "in_stock"
    assert stock[missing["id"]]["length_mm"] == 3000
    assert stock[used["id"]]["status"] == "cut"

    async with sessions() as db:
        events = (await db.execute(select(ActivityEvent).where(ActivityEvent.action == "missing"))).scalars().all()
        assemble = (await db.execute(select(ActivityEvent).where(ActivityEvent.action == "assemble"))).scalar_one()
    assert len(events) == 1  # the same id twice is one entry
    event = events[0]
    assert (event.stock_item_id, event.material_id, event.user_id) == (missing["id"], material["id"], user.id)
    assert event.length_mm == 3000
    assert event.details == {"assembly_id": assembly_id, "name": "Ворота", "code": missing["code"], "status": "in_stock"}
    assert assemble.details["missing"] == [missing["code"]]

    journal = await client.get("/activity/?action=missing", headers=headers)
    # Workers cannot read the journal; the administrator can
    assert journal.status_code == 403


async def test_admin_sees_missing_items_in_the_journal(client, admin, worker, material, receive):
    _, headers = worker
    missing = (await receive(3000))[0]
    await receive(4000)
    planned = await plan(client, headers, [line(material, (2000, 1, True))], exclude_item_ids=[missing["id"]])
    assert (await finish(client, headers, planned, missing_item_ids=[missing["id"]])).status_code == 201
    journal = await client.get("/activity/?action=missing", headers=admin[1])
    assert journal.status_code == 200, journal.text
    body = journal.json()
    entries = body["items"] if isinstance(body, dict) else body
    assert [e["details"]["code"] for e in entries] == [missing["code"]]


async def test_a_missing_item_cannot_be_cut_in_the_same_assembly(client, worker, material, receive, sessions):
    _, headers = worker
    item = (await receive(3000))[0]
    planned = await plan(client, headers, [line(material, (2000, 1, True))])
    response = await finish(client, headers, planned, missing_item_ids=[item["id"]])
    assert response.status_code == 422
    assert (await items(client, headers, material["id"]))[item["id"]]["status"] == "in_stock"
    async with sessions() as db:
        actions = (await db.execute(select(ActivityEvent.action))).scalars().all()
    assert set(actions) == {"receive"}  # nothing of the assembly was saved


async def test_unknown_missing_item_rolls_everything_back(client, worker, material, receive):
    _, headers = worker
    item = (await receive(3000))[0]
    planned = await plan(client, headers, [line(material, (2000, 1, True))])
    response = await finish(client, headers, planned, missing_item_ids=[999999])
    assert response.status_code == 404
    assert (await items(client, headers, material["id"]))[item["id"]]["status"] == "in_stock"


async def test_repeat_with_missing_items_journals_them_once(client, worker, material, receive, sessions):
    _, headers = worker
    missing = (await receive(3000))[0]
    await receive(4000)
    planned = await plan(client, headers, [line(material, (2000, 1, True))], exclude_item_ids=[missing["id"]])
    same = key()
    assert (await finish(client, headers, planned, client_key=same, missing_item_ids=[missing["id"]])).status_code == 201
    assert (await finish(client, headers, planned, client_key=same, missing_item_ids=[missing["id"]])).status_code == 200
    async with sessions() as db:
        events = (await db.execute(select(ActivityEvent).where(ActivityEvent.action == "missing"))).scalars().all()
    assert len(events) == 1
