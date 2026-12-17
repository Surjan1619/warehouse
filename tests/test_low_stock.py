"""Low-stock warnings (item 8): minimums set by the admin, the list, what is left after an assembly."""
from tests.test_assemblies import line, make_product, plan


async def set_material_minimum(client, headers, material_id, mm):
    return await client.put(f"/materials/{material_id}/minimum", json={"min_stock_mm": mm}, headers=headers)


async def set_product_minimum(client, headers, product_id, quantity):
    return await client.put(f"/products/{product_id}/minimum", json={"min_quantity": quantity}, headers=headers)


async def low(client, headers):
    response = await client.get("/low-stock/", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# --- Who sets the minimum ---

async def test_only_the_admin_sets_minimums(client, admin, worker, material):
    _, admin_headers = admin
    _, headers = worker
    product = await make_product(client, headers, quantity=5)
    assert (await set_material_minimum(client, headers, material["id"], 50000)).status_code == 403
    assert (await set_product_minimum(client, headers, product["id"], 3)).status_code == 403

    response = await set_material_minimum(client, admin_headers, material["id"], 50000)
    assert response.status_code == 200, response.text
    assert response.json()["min_stock_mm"] == 50000
    response = await set_product_minimum(client, admin_headers, product["id"], 3)
    assert response.status_code == 200, response.text
    assert response.json()["min_quantity"] == 3
    # The lists the site loads show it
    materials = (await client.get("/materials/", headers=headers)).json()
    assert next(m for m in materials if m["id"] == material["id"])["min_stock_mm"] == 50000
    products = (await client.get("/products/", headers=headers)).json()
    assert next(p for p in products if p["id"] == product["id"])["min_quantity"] == 3


async def test_empty_or_zero_takes_the_minimum_away(client, admin, material):
    _, admin_headers = admin
    await set_material_minimum(client, admin_headers, material["id"], 50000)
    assert (await set_material_minimum(client, admin_headers, material["id"], 0)).json()["min_stock_mm"] is None
    await set_material_minimum(client, admin_headers, material["id"], 50000)
    assert (await set_material_minimum(client, admin_headers, material["id"], None)).json()["min_stock_mm"] is None


async def test_bad_minimums_are_refused(client, admin, material):
    _, admin_headers = admin
    assert (await set_material_minimum(client, admin_headers, material["id"], -1)).status_code == 422
    assert (await set_material_minimum(client, admin_headers, 999999, 1000)).status_code == 404
    assert (await set_product_minimum(client, admin_headers, 999999, 1)).status_code == 404


# --- The list ---

async def test_nothing_warns_without_a_minimum(client, worker, material, receive):
    _, headers = worker
    await receive(1000)
    await make_product(client, headers, quantity=0)
    assert await low(client, headers) == []


async def test_a_material_counts_its_free_metres(client, admin, worker, material, receive):
    _, admin_headers = admin
    _, headers = worker
    pipes = await receive(6000, count=2)
    await set_material_minimum(client, admin_headers, material["id"], 12000)
    assert await low(client, headers) == []  # 12 m of 12 m: not below

    # A reserved piece belongs to an order: it is not free
    order = (await client.post("/orders/", json={"customer_name": "X", "number": "L-1"}, headers=headers)).json()
    await client.post(f"/stock-items/{pipes[0]['id']}/assign", json={"order_id": order["id"]}, headers=headers)
    assert await low(client, headers) == [
        {"kind": "material", "id": material["id"], "name": material["name"], "unit": "мм", "left": 6000, "minimum": 12000}
    ]


async def test_cutting_keeps_the_metres_that_go_back(client, admin, worker, material, receive):
    _, admin_headers = admin
    _, headers = worker
    [pipe] = await receive(6000)
    await set_material_minimum(client, admin_headers, material["id"], 5000)
    # 2 m used up, 4 m back on the shelf
    await client.post("/cuts/", json={"source_item_id": pipe["id"], "pieces": [{"length_mm": 2000, "used": True}]}, headers=headers)
    [entry] = await low(client, headers)
    assert entry["left"] == 4000


async def test_goods_below_and_the_shortest_first(client, admin, worker, material, receive):
    _, admin_headers = admin
    _, headers = worker
    await receive(9000)
    motors = await make_product(client, headers, name="Мотор", quantity=1)
    remotes = await make_product(client, headers, name="Пульт", quantity=8)
    caps = await make_product(client, headers, name="Крышка", quantity=20)
    await set_product_minimum(client, admin_headers, motors["id"], 4)    # 1 of 4
    await set_product_minimum(client, admin_headers, remotes["id"], 10)  # 8 of 10
    await set_product_minimum(client, admin_headers, caps["id"], 10)     # enough
    await set_material_minimum(client, admin_headers, material["id"], 18000)  # 9 m of 18
    names = [(e["kind"], e["name"], e["left"]) for e in await low(client, headers)]
    assert names == [("product", "Мотор", 1), ("material", material["name"], 9000), ("product", "Пульт", 8)]


async def test_low_stock_needs_a_login(client):
    assert (await client.get("/low-stock/")).status_code == 401


# --- While collecting ---

async def test_the_plan_says_how_much_will_be_left(client, worker, material, receive):
    _, headers = worker
    await receive(6000)
    await receive(3000)
    # 2 000 into the gate, 1 000 back to stock, from the 3 m piece: remainder 0
    planned = await plan(client, headers, [line(material, (2000, 1, True), (1000, 1, False))])
    [planned_material] = planned["materials"]
    assert planned_material["in_stock_mm"] == 9000
    assert planned_material["left_after_mm"] == 7000


async def test_a_kept_remainder_stays_in_the_count(client, worker, material, receive):
    _, headers = worker
    await receive(6000)
    planned = await plan(client, headers, [line(material, (2500, 1, True))])
    assert planned["materials"][0]["left_after_mm"] == 3500
