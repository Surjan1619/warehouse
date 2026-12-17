"""Quick lengths: the lengths of each material used most often lately, from the journal."""
from collections import Counter
from datetime import timedelta

from sqlalchemy import update

from app.models.Alchemy_models import ActivityEvent
from app.repo.quick_lengths import WINDOW_DAYS, pick
from tests.test_assemblies import finish


async def quick(client, headers, kind="cut", **params):
    response = await client.get("/materials/quick-lengths", params={"kind": kind, **params}, headers=headers)
    assert response.status_code == 200, response.text
    return {row["material_id"]: row["lengths_mm"] for row in response.json()}


async def cut(client, headers, source, *lengths):
    body = {"source_item_id": source["id"], "pieces": [{"length_mm": length} for length in lengths]}
    response = await client.post("/cuts/", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_most_frequent_first_shown_short_to_long():
    counts = Counter({3000: 5, 2700: 5, 1500: 1, 900: 3, 6000: 2, 500: 2, 700: 2})
    # 2700 and 3000 lead, then 900, then the 2s by length: 500, 700 (6000 drops out)
    assert pick(counts, limit=5) == [500, 700, 900, 2700, 3000]
    assert pick(Counter()) == []


async def test_without_history_there_are_none(client, worker, material):
    _, headers = worker
    assert await quick(client, headers) == {}
    assert await quick(client, headers, "receive") == {}


async def test_cut_lengths_count_once_per_cut(client, worker, material, receive):
    _, headers = worker
    first, second, third = await receive(7000, count=3)
    await cut(client, headers, first, 1000, 1000, 1000)  # one job: 1000 counts once
    await cut(client, headers, second, 2700)
    await cut(client, headers, third, 2700, 1000)
    assert await quick(client, headers) == {material["id"]: [1000, 2700]}
    # Only the most frequent ones when asked for fewer: 1000 and 2700 tie at 2, the shorter wins
    assert await quick(client, headers, limit=1) == {material["id"]: [1000]}


async def test_received_lengths_are_for_receiving(client, worker, material, receive):
    _, headers = worker
    await receive(6000, count=4)
    await receive(7000)
    await receive(6000)
    assert await quick(client, headers, "receive") == {material["id"]: [6000, 7000]}
    # Receiving is not cutting
    assert await quick(client, headers, "cut") == {}


async def test_undone_and_old_entries_do_not_count(client, worker, material, receive, sessions):
    _, headers = worker
    first, second = await receive(7000, count=2)
    undone = await cut(client, headers, first, 1200)
    assert (await client.post(f"/cuts/{undone['id']}/cancel", headers=headers)).status_code == 200
    await cut(client, headers, second, 3300)
    assert await quick(client, headers) == {material["id"]: [3300]}

    async with sessions() as db:
        await db.execute(
            update(ActivityEvent)
            .where(ActivityEvent.action == "cut")
            .values(created_at=ActivityEvent.created_at - timedelta(days=WINDOW_DAYS + 1))
        )
        await db.commit()
    assert await quick(client, headers) == {}


async def test_assembly_cuts_count_too(client, worker, material, receive):
    _, headers = worker
    await receive(7000)
    body = {"materials": [{"material_id": material["id"], "pieces": [{"length_mm": 2500, "quantity": 2, "used": True}]}]}
    planned = (await client.post("/assemblies/plan", json=body, headers=headers)).json()
    assert (await finish(client, headers, planned)).status_code == 201
    assert await quick(client, headers) == {material["id"]: [2500]}


async def test_unknown_kind_is_refused(client, worker):
    _, headers = worker
    response = await client.get("/materials/quick-lengths", params={"kind": "scrap"}, headers=headers)
    assert response.status_code == 422


async def test_needs_a_login(client):
    assert (await client.get("/materials/quick-lengths")).status_code == 401


async def test_a_document_counts_as_receiving(client, worker):
    from tests.spec_files import make_spec
    from tests.test_imports import confirm

    _, headers = worker
    data = make_spec([["S-1", "GR90", "Шина направляющая", "213", "6", "м", 12]])
    assert (await confirm(client, headers, data)).status_code == 201
    assert list((await quick(client, headers, "receive")).values()) == [[6000]]


async def test_cut_is_the_default_and_the_limit_is_checked(client, worker, material, receive):
    _, headers = worker
    [pipe] = await receive(7000)
    await cut(client, headers, pipe, 2500)
    response = await client.get("/materials/quick-lengths", headers=headers)
    assert {row["material_id"]: row["lengths_mm"] for row in response.json()} == {material["id"]: [2500]}
    for limit in (0, 13):
        response = await client.get("/materials/quick-lengths", params={"limit": limit}, headers=headers)
        assert response.status_code == 422


async def test_lengths_of_each_material_are_apart(client, worker, material, receive):
    _, headers = worker
    other = (await client.post("/materials/", json={"name": "Профиль 55"}, headers=headers)).json()
    await receive(6000)
    response = await client.post("/stock-items/", json={"material_id": other["id"], "length_mm": 5000}, headers=headers)
    assert response.status_code == 201
    assert await quick(client, headers, "receive") == {material["id"]: [6000], other["id"]: [5000]}
