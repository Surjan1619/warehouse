"""
End-to-end scenarios: whole working days through the HTTP API, from logging in
to undoing, the way the site drives the server.

Unlike the other test files these log in with a password (POST /auth/login)
instead of making tokens, and every step goes through the public API. Each
scenario checks the state of the whole warehouse at the end, not only the
answer of the last request.
"""
import uuid

from tests.conftest import TEST_PASSWORD
from tests.test_assemblies import cuts_of, new_customer
from tests.test_imports import RUB, confirm

WORKER_PASSWORD = "aram-warehouse-1"


# --- Helpers: everything through the API ---

async def login(client, username, password):
    response = await client.post("/auth/login", data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def ok(response, *codes):
    """The response body, after checking its status (200 or 201 unless told)."""
    assert response.status_code in (codes or (200, 201)), response.text
    return response.json()


async def post(client, headers, path, body=None):
    return await ok(await client.post(path, json=body, headers=headers))


async def get(client, headers, path, **params):
    return await ok(await client.get(path, params=params, headers=headers))


async def free_length(client, headers, material_id):
    pieces = await get(client, headers, "/stock-items/", material_id=material_id, status="in_stock")
    return sum(p["length_mm"] for p in pieces)


async def quantity(client, headers, product_id):
    return next(p for p in await get(client, headers, "/products/") if p["id"] == product_id)["quantity"]


async def low_names(client, headers):
    return [(e["name"], e["left"], e["minimum"]) for e in await get(client, headers, "/low-stock/")]


async def my_actions(client, headers):
    return await get(client, headers, "/actions/recent", limit=50)


def first(actions, action):
    return next(a for a in actions if a["event"]["action"] == action)


# --- 1. A whole day: people, catalogue, receipt, assembly, warnings, undo ---

async def test_a_working_day_from_login_to_undo(client, make_user):
    await make_user("boss", role="admin")
    boss = await login(client, "boss", TEST_PASSWORD)

    # The admin opens an account for a new worker, who logs in with it
    aram = await post(client, boss, "/users/", {"username": "aram", "password": WORKER_PASSWORD})
    assert aram["role"] == "worker" and aram["is_active"] is True
    worker = await login(client, "aram", WORKER_PASSWORD)
    assert (await get(client, worker, "/auth/me"))["username"] == "aram"

    # The worker sets up what arrived: a place, a material, pipes and goods
    shelf = await post(client, worker, "/locations/", {"name": "Стеллаж A"})
    shaft = await post(client, worker, "/materials/", {"name": "Вал октогональный RT70x1,2, цвет 00"})
    pipes = await post(client, worker, "/stock-items/", {
        "material_id": shaft["id"], "length_mm": 6000, "count": 3, "location_id": shelf["id"],
    })
    assert [p["code"] for p in pipes] == ["T-000001", "T-000002", "T-000003"]
    assert all(p["created_by"]["username"] == "aram" for p in pipes)
    motor = await post(client, worker, "/products/", {"name": "Мотор AM2-PP/60", "quantity": 0})
    remote = await post(client, worker, "/products/", {"name": "Пульт 4-канальный", "quantity": 0})
    await post(client, worker, f"/products/{motor['id']}/receive", {"quantity": 4})
    await post(client, worker, f"/products/{remote['id']}/receive", {"quantity": 10})

    # The admin sets minimums; nothing is low yet
    await ok(await client.put(f"/materials/{shaft['id']}/minimum", json={"min_stock_mm": 15000}, headers=boss))
    await ok(await client.put(f"/products/{motor['id']}/minimum", json={"min_quantity": 3}, headers=boss))
    assert await low_names(client, worker) == []

    # A gate for a customer: one shaft of 3 380, a motor and two remotes
    customer = await new_customer(client, worker, name="Ваге Саркисян")
    goods = [{"product_id": motor["id"], "quantity": 1}, {"product_id": remote["id"], "quantity": 2}]
    planned = await post(client, worker, "/assemblies/plan", {
        "materials": [{"material_id": shaft["id"], "pieces": [{"length_mm": 3380, "quantity": 1, "used": True}]}],
        "products": goods,
    })
    assert planned["ok"] is True
    [line] = planned["materials"]
    # 18 m free now; one 6 m pipe is cut, its 2 620 mm remainder comes back
    assert (line["in_stock_mm"], line["left_after_mm"]) == (18000, 14620)
    assembly = await post(client, worker, "/assemblies/", {
        "client_key": uuid.uuid4().hex, "customer_id": customer["id"], "name": "Ворота 3500x2400",
        "cuts": cuts_of(planned), "products": goods,
    })
    assert assembly["customer"]["name"] == "Ваге Саркисян"
    assert assembly["user"]["username"] == "aram"

    # What the warehouse looks like now
    pieces = await get(client, worker, "/stock-items/", material_id=shaft["id"])
    by_status = sorted((p["status"], p["length_mm"]) for p in pieces)
    assert by_status == [("cut", 6000), ("in_stock", 2620), ("in_stock", 6000), ("in_stock", 6000), ("used", 3380)]
    assert all(p["location"]["name"] == "Стеллаж A" for p in pieces)  # pieces stay where the pipe was
    assert await free_length(client, worker, shaft["id"]) == 14620
    assert (await quantity(client, worker, motor["id"]), await quantity(client, worker, remote["id"])) == (3, 8)

    # The shaft is now below its minimum; the motor is at it, which is not below
    assert await low_names(client, worker) == [("Вал октогональный RT70x1,2, цвет 00", 14620, 15000)]
    # One more motor given out: the motor is the most urgent now
    await post(client, worker, f"/products/{motor['id']}/issue", {"quantity": 1})
    assert [name for name, _, _ in await low_names(client, worker)] == ["Мотор AM2-PP/60", "Вал октогональный RT70x1,2, цвет 00"]

    # The admin sees the whole day in the journal, all by the worker
    journal = await get(client, boss, "/activity/", limit=100)
    actions = sorted(e["action"] for e in journal["items"])
    # Receipt; motor and remote received; the assembly with its cut, the used piece and two goods lines;
    # the extra motor
    assert actions == sorted(["receive", "product_receive", "product_receive", "assemble", "cut", "use",
                              "product_issue", "product_issue", "product_issue"]), actions
    assert {e["user"]["username"] for e in journal["items"]} == {"aram"}

    # The worker's own day, newest first
    day = await my_actions(client, worker)
    assert day[0]["event"]["action"] == "product_issue"
    # The extra motor goes back, then the whole assembly
    await post(client, worker, f"/actions/{day[0]['event']['id']}/undo")
    assert await quantity(client, worker, motor["id"]) == 3
    undone = await post(client, worker, f"/actions/{first(day, 'assemble')['event']['id']}/undo")
    assert undone["state"] == "undone"

    # Back to how the morning ended: all pipes whole, goods counted, no warnings
    pieces = await get(client, worker, "/stock-items/", material_id=shaft["id"])
    assert sorted((p["status"], p["length_mm"]) for p in pieces) == [
        ("cancelled", 2620), ("cancelled", 3380), ("in_stock", 6000), ("in_stock", 6000), ("in_stock", 6000),
    ]
    assert (await quantity(client, worker, motor["id"]), await quantity(client, worker, remote["id"])) == (4, 10)
    assert await low_names(client, worker) == []
    # Undoing twice changes nothing
    again = await client.post(f"/actions/{first(day, 'assemble')['event']['id']}/undo", headers=worker)
    assert again.status_code in (400, 409), again.text
    assert await quantity(client, worker, motor["id"]) == 4


# --- 2. Accounts: who may log in and reach what, through a day ---

async def test_accounts_and_rights_through_a_day(client, make_user):
    await make_user("boss", role="admin")
    boss = await login(client, "boss", TEST_PASSWORD)
    aram = await post(client, boss, "/users/", {"username": "aram", "password": WORKER_PASSWORD})
    worker = await login(client, "aram", WORKER_PASSWORD)

    # Admin pages are closed to the worker, open to the admin
    for path in ("/users/", "/activity/"):
        assert (await client.get(path, headers=worker)).status_code == 403
        assert (await client.get(path, headers=boss)).status_code == 200
    assert (await client.post("/maintenance/clear", json={"password": TEST_PASSWORD, "stock": True},
                              headers=worker)).status_code == 403
    assert (await client.post("/users/", json={"username": "x" * 5, "password": "y" * 12}, headers=worker)).status_code == 403

    # The worker leaves: the admin switches the account off, the old token stops working at once.
    # A refused login answers 400 whatever the reason, so it does not tell which names exist
    await ok(await client.patch(f"/users/{aram['id']}", json={"is_active": False}, headers=boss))
    assert (await client.get("/products/", headers=worker)).status_code == 401
    assert (await client.post("/auth/login", data={"username": "aram", "password": WORKER_PASSWORD})).status_code == 400
    # Back at work: switched on, and a new password
    await ok(await client.patch(f"/users/{aram['id']}", json={"is_active": True, "password": "new-password-22"}, headers=boss))
    assert (await client.post("/auth/login", data={"username": "aram", "password": WORKER_PASSWORD})).status_code == 400
    worker = await login(client, "aram", "new-password-22")
    assert (await client.get("/products/", headers=worker)).status_code == 200

    # Guessing a password: closed after 5 wrong tries, even for the right one
    for _ in range(5):
        assert (await client.post("/auth/login", data={"username": "aram", "password": "wrong-guess-1"})).status_code == 400
    locked = await client.post("/auth/login", data={"username": "aram", "password": "new-password-22"})
    assert locked.status_code == 429 and "Retry-After" in locked.headers
    # Another account is not locked by it
    assert (await client.post("/auth/login", data={"username": "boss", "password": TEST_PASSWORD})).status_code == 200

    # No token, a broken token: 401, never 500
    assert (await client.get("/products/")).status_code == 401
    assert (await client.get("/products/", headers={"Authorization": "Bearer not-a-token"})).status_code == 401


# --- 3. A supplier's document, then work from it, then taking it back ---

async def test_document_received_used_and_taken_back(client, make_user):
    await make_user("boss", role="admin")
    boss = await login(client, "boss", TEST_PASSWORD)
    await post(client, boss, "/users/", {"username": "aram", "password": WORKER_PASSWORD})
    worker = await login(client, "aram", WORKER_PASSWORD)

    result = await ok(await confirm(client, worker, RUB), 201)
    assert result["stock_pieces"] == 3075
    # The same document again is refused
    assert (await confirm(client, worker, RUB)).status_code == 409

    # Cut one piece of an imported profile for a customer
    pieces = await get(client, worker, "/stock-items/", status="in_stock")
    source = max(pieces, key=lambda p: p["length_mm"])
    material_id = source["material"]["id"]
    before = await free_length(client, worker, material_id)
    planned = await post(client, worker, "/assemblies/plan", {
        "materials": [{"material_id": material_id, "pieces": [{"length_mm": 1000, "quantity": 1, "used": True}]}],
    })
    customer = await new_customer(client, worker)
    await post(client, worker, "/assemblies/", {
        "client_key": uuid.uuid4().hex, "customer_id": customer["id"], "cuts": cuts_of(planned),
    })
    assert await free_length(client, worker, material_id) == before - 1000

    # The document cannot be taken back while a piece of it is cut
    day = await my_actions(client, worker)
    document = first(day, "import")
    assert (await client.post(f"/actions/{document['event']['id']}/undo", headers=worker)).status_code in (400, 409)
    assert await free_length(client, worker, material_id) == before - 1000

    # Undo the assembly first, then the document: nothing of it is left in stock
    await post(client, worker, f"/actions/{first(day, 'assemble')['event']['id']}/undo")
    await post(client, worker, f"/actions/{document['event']['id']}/undo")
    assert await get(client, worker, "/stock-items/", status="in_stock") == []
    assert all(p["quantity"] == 0 for p in await get(client, worker, "/products/"))
    # Taken back, the same document can be received again
    again = await ok(await confirm(client, worker, RUB), 201)
    assert again["stock_pieces"] == 3075


# --- 4. "Сборка 2": a gate by its size, from the template to the shelves ---

async def test_a_gate_by_size_from_template_to_finished(client, make_user):
    await make_user("aram")
    worker = await login(client, "aram", TEST_PASSWORD)

    catalogue = {
        "box": ("Короб защитный роллетный SB45/300, цвет 213", 7000, 1),
        "shaft": ("Вал октогональный RT70x1,2, цвет 00", 6000, 1),
        "slats": ("Профиль роллетный AG/77, цвет 213", 7000, 15),
        "bottom": ("Профиль концевой роллетный AEG/77, цвет 213", 7000, 1),
        "rails": ("Шина направляющая GR90x34IE, цвет 213", 6000, 1),
    }
    materials = {}
    for role, (name, length, count) in catalogue.items():
        materials[role] = await post(client, worker, "/materials/", {"name": name, "color": name.rsplit(" ", 1)[1]})
        await post(client, worker, "/stock-items/", {"material_id": materials[role]["id"], "length_mm": length, "count": count})
    motor = await post(client, worker, "/products/", {"name": "Внутривальный электропривод AM2-PP/60-15", "quantity": 2})

    bill = await post(client, worker, "/gates/bill", {"width_mm": 3500, "height_mm": 2400, "colour": "213"})
    lines = {line["role"]: line for line in bill["lines"]}
    for role, material in materials.items():
        assert lines[role]["chosen_id"] == material["id"], (role, lines[role])
    assert lines["motor"]["chosen_id"] == motor["id"]

    # The list becomes an ordinary assembly, as the site does it (toAssemblyDraft)
    material_lines = [
        {"material_id": line["chosen_id"], "pieces": [{"length_mm": line["length_mm"], "quantity": line["quantity"], "used": True}]}
        for line in bill["lines"] if line["kind"] == "material" and line["chosen_id"]
    ]
    goods = [{"product_id": motor["id"], "quantity": 1}]
    planned = await post(client, worker, "/assemblies/plan", {"materials": material_lines, "products": goods})
    assert planned["ok"] is True, [m["unplaced"] for m in planned["materials"]]
    customer = await new_customer(client, worker)
    await post(client, worker, "/assemblies/", {
        "client_key": uuid.uuid4().hex, "customer_id": customer["id"], "cuts": cuts_of(planned), "products": goods,
    })

    # Every piece of the bill was taken, of its length, and nothing else
    for role, material in materials.items():
        used = [p for p in await get(client, worker, "/stock-items/", material_id=material["id"], status="used")]
        assert sorted(p["length_mm"] for p in used) == [lines[role]["length_mm"]] * lines[role]["quantity"], role
    # 30 slats of 3 390 from 7 000 profiles: two per profile, all 15 cut
    slat_sources = await get(client, worker, "/stock-items/", material_id=materials["slats"]["id"], status="cut")
    assert len(slat_sources) == 15
    assert await quantity(client, worker, motor["id"]) == 1


# --- 5. Cutting for stock, a pipe not in place, quick lengths, undo ---

async def test_cut_for_stock_with_a_missing_pipe(client, make_user):
    await make_user("boss", role="admin")
    await make_user("aram")
    boss = await login(client, "boss", TEST_PASSWORD)
    worker = await login(client, "aram", TEST_PASSWORD)
    material = await post(client, worker, "/materials/", {"name": "Шина направляющая GR90x34IE, цвет 213"})
    long_pipe, short_pipe = await post(client, worker, "/stock-items/", {"material_id": material["id"], "length_mm": 6000, "count": 2})

    # The plan picks the first pipe, the worker does not find it and picks again without it
    line = {"material_id": material["id"], "pieces": [{"length_mm": 2100, "quantity": 2, "used": False}]}
    first_plan = await post(client, worker, "/assemblies/plan", {"materials": [line]})
    planned_id = first_plan["materials"][0]["cuts"][0]["item"]["id"]
    second_plan = await post(client, worker, "/assemblies/plan", {"materials": [line], "exclude_item_ids": [planned_id]})
    other_id = second_plan["materials"][0]["cuts"][0]["item"]["id"]
    assert other_id != planned_id
    cuts = await post(client, worker, "/cuts/batch", {"cuts": cuts_of(second_plan), "missing_item_ids": [planned_id]})
    assert len(cuts) == 1

    # Two pieces of 2 100 and the 1 800 remainder are in stock; the missing pipe is untouched
    free = sorted(p["length_mm"] for p in await get(client, worker, "/stock-items/", material_id=material["id"], status="in_stock"))
    assert free == [1800, 2100, 2100, 6000]
    journal = await get(client, boss, "/activity/", action="missing")
    assert [e["stock_item"]["id"] for e in journal["items"]] == [planned_id]

    # 2 100 is now a quick length of this material
    quick = await get(client, worker, "/materials/quick-lengths", kind="cut")
    assert {"material_id": material["id"], "lengths_mm": [2100]} in quick

    # Undo the cut: the pipe is whole again, the pieces cancelled; the "missing" mark cannot be undone
    day = await my_actions(client, worker)
    await post(client, worker, f"/actions/{first(day, 'cut')['event']['id']}/undo")
    free = sorted(p["length_mm"] for p in await get(client, worker, "/stock-items/", material_id=material["id"], status="in_stock"))
    assert free == [6000, 6000]
    # An undone cut no longer counts for quick lengths
    assert all(q["material_id"] != material["id"] for q in await get(client, worker, "/materials/quick-lengths", kind="cut"))


# --- 6. Two workers on the same day: each sees and undoes only their own ---

async def test_two_workers_each_with_their_own_day(client, make_user):
    await make_user("boss", role="admin")
    for name in ("aram", "vahe"):
        await make_user(name)
    boss = await login(client, "boss", TEST_PASSWORD)
    aram = await login(client, "aram", TEST_PASSWORD)
    vahe = await login(client, "vahe", TEST_PASSWORD)
    material = await post(client, aram, "/materials/", {"name": "Профиль роллетный AG/77, цвет 213"})
    [pipe] = await post(client, aram, "/stock-items/", {"material_id": material["id"], "length_mm": 7000})
    cut = await post(client, aram, "/cuts/", {"source_item_id": pipe["id"], "pieces": [{"length_mm": 3390}]})

    # Vahe does not see Aram's actions and cannot undo or cancel them
    assert await my_actions(client, vahe) == []
    aram_day = await my_actions(client, aram)
    assert {a["event"]["action"] for a in aram_day} == {"receive", "cut"}
    assert (await client.post(f"/actions/{first(aram_day, 'cut')['event']['id']}/undo", headers=vahe)).status_code == 403
    assert (await client.post(f"/cuts/{cut['id']}/cancel", headers=vahe)).status_code == 403
    assert (await client.patch(f"/stock-items/{pipe['id']}", json={"length_mm": 6990}, headers=vahe)).status_code == 403
    # Vahe's stock list does not offer him the button either: the cut is Aram's
    [listed] = await get(client, vahe, "/stock-items/", material_id=material["id"], status="cut")
    assert listed["cut_by_id"] != (await get(client, vahe, "/auth/me"))["id"]

    # The admin may: cancels Aram's cut from the stock page
    await post(client, boss, f"/cuts/{cut['id']}/cancel")
    assert (await get(client, aram, f"/stock-items/{pipe['id']}"))["status"] == "in_stock"
    # Aram's day shows the cut as undone, not gone
    cut_action = first(await my_actions(client, aram), "cut")
    assert cut_action["event"]["undone_at"] is not None
