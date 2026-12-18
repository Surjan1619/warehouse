"""
Harder end-to-end checks: long random sequences of cuts and cancellations with
the whole warehouse checked after every step, workers acting at the same
moment, and malformed requests that must never crash the server.
"""
import asyncio
import random
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.main import app

from app.models.Alchemy_models import CutOperation, StockItem
from tests.test_assemblies import cuts_of, make_product, new_customer, plan, line
from tests.test_imports import RUB, confirm

LIVE = ("in_stock", "reserved", "used", "scrap")  # pieces that physically exist


async def snapshot(sessions):
    async with sessions() as db:
        items = (await db.execute(select(StockItem))).scalars().all()
        cuts = (await db.execute(select(CutOperation))).scalars().all()
        return {i.id: i for i in items}, cuts


async def check_warehouse(sessions, received_mm: int):
    """Every rule that must hold for the whole warehouse at any moment."""
    items, cuts = await snapshot(sessions)
    active = [c for c in cuts if c.cancelled_at is None]
    children = {}
    for item in items.values():
        if item.cut_operation_id is not None:
            children.setdefault(item.cut_operation_id, []).append(item)

    for cut in cuts:
        pieces = children.get(cut.id, [])
        source = items[cut.source_item_id]
        assert pieces, f"cut {cut.id} has no pieces"
        if cut.cancelled_at is None:
            # The cutting invariant: the source is exactly its pieces plus what the saw took
            assert source.length_mm == sum(p.length_mm for p in pieces) + cut.kerf_loss_mm, cut.id
            assert source.status == "cut", (cut.id, source.status)
            assert all(p.status != "cancelled" for p in pieces), cut.id
        else:
            assert all(p.status == "cancelled" for p in pieces), cut.id
    # A piece is cut at most once at a time
    sources = [c.source_item_id for c in active]
    assert len(sources) == len(set(sources))
    # Whatever is "cut" has a standing cut
    assert {i.id for i in items.values() if i.status == "cut"} == set(sources)
    # Not a millimetre appears or disappears: what was received is in pieces or in the saw
    live = sum(i.length_mm for i in items.values() if i.status in LIVE)
    assert live + sum(c.kerf_loss_mm for c in active) == received_mm
    return items, active


# --- 1. Random cuts and cancellations, checked after every step ---

@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
async def test_random_cuts_and_cancels_keep_every_millimetre(client, worker, sessions, seed):
    rng = random.Random(seed)
    _, headers = worker
    response = await client.post(
        "/materials/", json={"name": f"Профиль {seed}", "kerf_mm": 3, "min_usable_length_mm": 300}, headers=headers
    )
    material = response.json()
    received = 0
    roots = {}
    for _ in range(8):
        length = rng.randrange(2000, 7001, 10)
        [pipe] = (await client.post("/stock-items/", json={"material_id": material["id"], "length_mm": length}, headers=headers)).json()
        roots[pipe["id"]] = length
        received += length
    await check_warehouse(sessions, received)

    cuts_done = cancels_done = refused = 0
    for step in range(60):
        items, active = await check_warehouse(sessions, received)
        free = [i for i in items.values() if i.status == "in_stock"]
        if active and (not free or rng.random() < 0.3):
            cut = rng.choice(active)
            further = [p for p in items.values() if p.cut_operation_id == cut.id and p.status == "cut"]
            response = await client.post(f"/cuts/{cut.id}/cancel", headers=headers)
            if further:
                assert response.status_code == 409, response.text
                refused += 1
            else:
                assert response.status_code == 200, response.text
                cancels_done += 1
        elif free:
            source = rng.choice(free)
            count = rng.randint(1, 3)
            pieces = [{"length_mm": rng.randrange(100, max(101, source.length_mm // count + 200), 5),
                       "used": rng.random() < 0.3} for _ in range(count)]
            response = await client.post("/cuts/", json={"source_item_id": source.id, "pieces": pieces}, headers=headers)
            asked = sum(p["length_mm"] for p in pieces)
            if asked + 3 * (count - 1) > source.length_mm:
                # Does not fit even with the last cut saved: refused, nothing written
                assert response.status_code == 400, response.text
                refused += 1
            elif response.status_code == 201:
                cuts_done += 1
            else:
                # Fits only without a cut for the remainder: still refused cleanly
                assert response.status_code == 400 and asked + 3 * count > source.length_mm, response.text
                refused += 1
    assert cuts_done > 10 and cancels_done > 3, (cuts_done, cancels_done, refused)

    # Cancel everything, newest first: every pipe is whole again, all pieces cancelled
    _, active = await check_warehouse(sessions, received)
    for cut in sorted(active, key=lambda c: c.id, reverse=True):
        response = await client.post(f"/cuts/{cut.id}/cancel", headers=headers)
        assert response.status_code == 200, response.text
    items, active = await check_warehouse(sessions, received)
    assert active == []
    for item in items.values():
        if item.id in roots:
            assert (item.status, item.length_mm) == ("in_stock", roots[item.id])
        else:
            assert item.status == "cancelled"
    # The site's stock overview agrees with the pieces
    summary = (await client.get("/stock-items/summary", params={"status": "in_stock"}, headers=headers)).json()
    [row] = summary
    assert (row["count"], row["total_length_mm"]) == (8, received)


# --- 2. At the same moment ---

async def test_two_assemblies_race_for_the_last_pipe(client, make_user, material, receive, sessions):
    _, aram = await make_user("aram")
    _, vahe = await make_user("vahe")
    [pipe] = await receive(6000)
    plans = [await plan(client, h, materials=[line(material, (4000, 1, True))]) for h in (aram, vahe)]
    assert all(p["materials"][0]["cuts"][0]["item"]["id"] == pipe["id"] for p in plans)

    async def finish(headers, planned):
        customer = await new_customer(client, headers)
        return await client.post("/assemblies/", json={
            "client_key": uuid.uuid4().hex, "customer_id": customer["id"], "cuts": cuts_of(planned),
        }, headers=headers)

    responses = await asyncio.gather(finish(aram, plans[0]), finish(vahe, plans[1]))
    codes = sorted(r.status_code for r in responses)
    assert codes[0] == 201 and 400 <= codes[1] < 500, [r.text for r in responses]
    _, cuts = await snapshot(sessions)
    assert len(cuts) == 1
    await check_warehouse(sessions, 6000)


async def test_the_last_motor_given_out_twice_at_once(client, make_user):
    _, aram = await make_user("aram")
    _, vahe = await make_user("vahe")
    motor = await make_product(client, aram, quantity=1)
    responses = await asyncio.gather(*(
        client.post(f"/products/{motor['id']}/issue", json={"quantity": 1}, headers=h) for h in (aram, vahe)
    ))
    assert sorted(r.status_code for r in responses) == [200, 400], [r.text for r in responses]
    [product] = (await client.get("/products/", headers=aram)).json()
    assert product["quantity"] == 0


async def test_undo_pressed_twice_at_once(client, worker, material, receive, sessions):
    _, headers = worker
    await receive(6000)
    motor = await make_product(client, headers, quantity=5)
    goods = [{"product_id": motor["id"], "quantity": 2}]
    planned = await plan(client, headers, materials=[line(material, (2500, 1, True))], products=goods)
    customer = await new_customer(client, headers)
    response = await client.post("/assemblies/", json={
        "client_key": uuid.uuid4().hex, "customer_id": customer["id"], "cuts": cuts_of(planned), "products": goods,
    }, headers=headers)
    assert response.status_code == 201, response.text
    [assembly] = [a for a in (await client.get("/actions/recent", headers=headers)).json() if a["event"]["action"] == "assemble"]

    responses = await asyncio.gather(*(
        client.post(f"/actions/{assembly['event']['id']}/undo", headers=headers) for _ in range(3)
    ))
    codes = sorted(r.status_code for r in responses)
    assert codes[0] == 200 and all(400 <= c < 500 for c in codes[1:]), [r.text for r in responses]
    # The motors came back once, not three times
    [product] = (await client.get("/products/", headers=headers)).json()
    assert product["quantity"] == 5
    await check_warehouse(sessions, 6000)


async def test_undo_a_receipt_while_its_pipe_is_being_cut(client, worker, receive, sessions):
    _, headers = worker
    [pipe] = await receive(6000)
    [receipt] = [a for a in (await client.get("/actions/recent", headers=headers)).json() if a["event"]["action"] == "receive"]
    undo, cut = await asyncio.gather(
        client.post(f"/actions/{receipt['event']['id']}/undo", headers=headers),
        client.post("/cuts/", json={"source_item_id": pipe["id"], "pieces": [{"length_mm": 2000}]}, headers=headers),
    )
    # Exactly one of them happens, and the warehouse stays whole either way
    assert sorted([undo.status_code < 300, cut.status_code < 300]) == [False, True], (undo.text, cut.text)
    items, active = await snapshot(sessions)
    if undo.status_code < 300:
        assert items[pipe["id"]].status == "cancelled" and active == []
        assert sum(i.length_mm for i in items.values() if i.status in LIVE) == 0
    else:
        await check_warehouse(sessions, 6000)


async def test_the_same_document_sent_twice_at_once(client, make_user, sessions):
    _, aram = await make_user("aram")
    _, vahe = await make_user("vahe")
    responses = await asyncio.gather(confirm(client, aram, RUB), confirm(client, vahe, RUB))
    assert sorted(r.status_code for r in responses) == [201, 409], [r.text for r in responses]
    items, _ = await snapshot(sessions)
    assert len(items) == 3075


# --- 3. Malformed requests never crash the server ---

@pytest_asyncio.fixture
async def soft(client):
    """Like `client`, but a crash comes back as a 500 answer instead of stopping the test."""
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as http:
        yield http


HUGE = 2**63
BAD_VALUES = [HUGE, -HUGE, 2**31, -1, 0, 1.5, "abc", "", None, [], {}, True, "1" * 10000]

ENDPOINTS = [
    ("post", "/stock-items/", {"material_id": 1, "length_mm": 6000, "count": 1, "location_id": None}),
    ("post", "/cuts/", {"source_item_id": 1, "pieces": [{"length_mm": 1000}], "kerf_mm": 0}),
    ("post", "/cuts/suggest", {"material_id": 1, "pieces_mm": [1000]}),
    ("post", "/assemblies/plan", {"materials": [{"material_id": 1, "pieces": [{"length_mm": 1000}]}], "products": []}),
    ("post", "/products/", {"name": "X", "quantity": 1, "location_id": None, "product_type_id": None}),
    ("post", "/products/1/receive", {"quantity": 1}),
    ("post", "/products/1/issue", {"quantity": 1}),
    ("post", "/materials/", {"name": "Y", "kerf_mm": 0, "min_usable_length_mm": 300}),
    ("post", "/locations/", {"name": "Z", "capacity": 10}),
    ("post", "/customers/", {"name": "Q", "phone": "091000000"}),
    ("post", "/gates/bill", {"width_mm": 3500, "height_mm": 2400, "choices": {}}),
    ("patch", "/stock-items/1", {"length_mm": 5000, "location_id": None, "note": None}),
    ("post", "/actions/1/undo", {"item_ids": [1]}),
]


@pytest.mark.parametrize("method,path,body", ENDPOINTS, ids=[f"{m} {p}" for m, p, _ in ENDPOINTS])
async def test_bad_values_are_refused_not_crashing(client, soft, worker, material, receive, method, path, body):
    _, headers = worker
    await receive(6000)
    await make_product(client, headers, quantity=5)
    rng = random.Random(path)
    crashes = []
    for field in body:
        for value in BAD_VALUES:
            sent = {**body, field: value}
            response = await getattr(soft, method)(path, json=sent, headers=headers)
            if response.status_code >= 500:
                crashes.append((field, repr(value)[:30], response.status_code))
    # Nested and missing fields too
    for _ in range(20):
        sent = {k: rng.choice(BAD_VALUES) for k in body if rng.random() < 0.5}
        response = await getattr(soft, method)(path, json=sent, headers=headers)
        if response.status_code >= 500:
            crashes.append(("mixed", repr(sent)[:60], response.status_code))
    for raw in ("not json", "[1,2", ""):
        response = await getattr(soft, method)(path, content=raw, headers={**headers, "Content-Type": "application/json"})
        if response.status_code >= 500:
            crashes.append(("raw", raw, response.status_code))
    assert crashes == []


@pytest.mark.parametrize("path", [
    "/stock-items/{n}", "/stock-items/{n}/history", "/products/{n}/receive", "/cuts/{n}/cancel",
    "/actions/{n}", "/materials/{n}/minimum", "/customers/{n}",
])
async def test_huge_ids_in_the_address_are_404_not_500(soft, admin, path):
    _, headers = admin
    crashes = []
    for n in (HUGE, 2**31, -1, 0):
        url = path.format(n=n)
        for method in ("get", "post", "put", "patch"):
            kwargs = {} if method == "get" else {"json": {}}
            response = await getattr(soft, method)(url, headers=headers, **kwargs)
            if response.status_code >= 500:
                crashes.append((method, url, response.status_code))
    assert crashes == []


# --- 4. A locked read sees the row as it is now (the double-cut bug of 18.12.2026) ---
# Finishing an assembly reads each pipe before cutting it. The cut then locks the
# row, but the session handed back the copy it had already read, with its old
# status: two workers finishing at the same moment both cut the same pipe.

async def test_a_cut_does_not_trust_an_earlier_read_of_its_pipe(client, worker, receive, sessions):
    from app.core.errors import DomainError
    from app.repo import cutting

    _, headers = worker
    [pipe] = await receive(6000)
    async with sessions() as db:
        stale = await db.get(StockItem, pipe["id"])
        assert stale.status == "in_stock"
        # Meanwhile someone else cuts it
        response = await client.post("/cuts/", json={"source_item_id": pipe["id"], "pieces": [{"length_mm": 2000}]}, headers=headers)
        assert response.status_code == 201, response.text
        with pytest.raises(DomainError):
            await cutting._apply_cut(db, pipe["id"], [{"length_mm": 3000}])
        await db.rollback()
    await check_warehouse(sessions, 6000)


async def test_giving_out_goods_does_not_trust_an_earlier_read(client, worker, sessions):
    from app.core.errors import DomainError
    from app.models.Alchemy_models import Product
    from app.repo import inventory

    _, headers = worker
    motor = await make_product(client, headers, quantity=1)
    async with sessions() as db:
        assert (await db.get(Product, motor["id"])).quantity == 1
        response = await client.post(f"/products/{motor['id']}/issue", json={"quantity": 1}, headers=headers)
        assert response.status_code == 200, response.text
        with pytest.raises(DomainError):
            await inventory.apply_quantity_change(db, motor["id"], -1, inventory.ISSUE, None)
        await db.rollback()
    [product] = (await client.get("/products/", headers=headers)).json()
    assert product["quantity"] == 0


async def test_cancelling_a_cut_does_not_trust_an_earlier_read(client, worker, receive, sessions):
    from app.core.errors import DomainError
    from app.repo import cutting

    _, headers = worker
    [pipe] = await receive(6000)
    cut = (await client.post("/cuts/", json={"source_item_id": pipe["id"], "pieces": [{"length_mm": 2000}]}, headers=headers)).json()
    async with sessions() as db:
        assert (await db.get(CutOperation, cut["id"])).cancelled_at is None
        assert (await client.post(f"/cuts/{cut['id']}/cancel", headers=headers)).status_code == 200
        with pytest.raises(DomainError):
            await cutting.apply_cancel_cut(db, cut["id"])
        await db.rollback()
    await check_warehouse(sessions, 6000)
