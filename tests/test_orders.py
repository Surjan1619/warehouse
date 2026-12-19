"""Orders: numbering, reserving pieces, closing an order and what happens to its pieces."""
import pytest


async def make_order(client, headers, **extra):
    body = {"customer_name": "Иванов", **extra}
    response = await client.post("/orders/", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def reserve(client, headers, item_id, order_id):
    response = await client.post(
        f"/stock-items/{item_id}/assign", json={"order_id": order_id}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()


async def close(client, headers, order_id, status):
    response = await client.patch(f"/orders/{order_id}", json={"status": status}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def item(client, headers, item_id):
    return (await client.get(f"/stock-items/{item_id}", headers=headers)).json()


# --- Creating and listing ---

async def test_orders_need_a_token(client):
    assert (await client.get("/orders/")).status_code == 401


async def test_number_is_generated_from_the_id(client, worker):
    _, headers = worker
    first = await make_order(client, headers)
    second = await make_order(client, headers)

    assert first["number"] == "ORD-00001"
    assert second["number"] == "ORD-00002"
    assert first["status"] == "new"


async def test_explicit_number_is_kept(client, worker):
    _, headers = worker
    order = await make_order(client, headers, number="2026-77")
    assert order["number"] == "2026-77"


async def test_duplicate_number_is_a_conflict(client, worker):
    _, headers = worker
    await make_order(client, headers, number="A-1")
    response = await client.post(
        "/orders/", json={"customer_name": "Петров", "number": "A-1"}, headers=headers
    )
    assert response.status_code == 409


async def test_generated_numbers_keep_working_after_a_conflict(client, worker):
    """A failed insert must not leave the session broken for the next order."""
    _, headers = worker
    await make_order(client, headers, number="A-1")
    await client.post("/orders/", json={"customer_name": "X", "number": "A-1"}, headers=headers)
    order = await make_order(client, headers)
    assert order["number"].startswith("ORD-")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"customer_name": ""},
        {"customer_name": "X", "width_mm": 0},
        {"customer_name": "X", "height_mm": -5},
        {"customer_name": "X", "number": ""},
    ],
)
async def test_invalid_order_is_rejected(client, worker, body):
    _, headers = worker
    assert (await client.post("/orders/", json=body, headers=headers)).status_code == 422


async def test_list_is_newest_first_and_filters_by_status(client, worker):
    _, headers = worker
    first = await make_order(client, headers)
    second = await make_order(client, headers)
    await close(client, headers, first["id"], "cancelled")

    listed = (await client.get("/orders/", headers=headers)).json()
    assert [o["id"] for o in listed] == [second["id"], first["id"]]

    new = (await client.get("/orders/", params={"status": "new"}, headers=headers)).json()
    assert [o["id"] for o in new] == [second["id"]]


async def test_unknown_status_filter_is_rejected(client, worker):
    _, headers = worker
    response = await client.get("/orders/", params={"status": "lost"}, headers=headers)
    assert response.status_code == 422


async def test_missing_order_is_404(client, worker):
    _, headers = worker
    assert (await client.get("/orders/999", headers=headers)).status_code == 404
    response = await client.patch("/orders/999", json={"note": "x"}, headers=headers)
    assert response.status_code == 404


async def test_patch_changes_only_given_fields(client, worker):
    _, headers = worker
    order = await make_order(client, headers, address="ул. Ленина, 1")
    response = await client.patch(f"/orders/{order['id']}", json={"note": "срочно"}, headers=headers)

    assert response.status_code == 200
    assert response.json()["note"] == "срочно"
    assert response.json()["address"] == "ул. Ленина, 1"
    assert response.json()["status"] == "new"


# --- Pieces of an order ---

async def test_detail_lists_reserved_pieces_and_their_total_length(client, worker, receive):
    _, headers = worker
    order = await make_order(client, headers)
    a, b, _free = await receive(3000, count=3)
    await reserve(client, headers, a["id"], order["id"])
    await reserve(client, headers, b["id"], order["id"])

    detail = (await client.get(f"/orders/{order['id']}", headers=headers)).json()

    assert [i["id"] for i in detail["items"]] == [a["id"], b["id"]]
    assert detail["total_length_mm"] == 6000
    assert all(i["status"] == "reserved" for i in detail["items"])


async def test_empty_order_has_zero_total(client, worker):
    _, headers = worker
    order = await make_order(client, headers)
    detail = (await client.get(f"/orders/{order['id']}", headers=headers)).json()
    assert detail["items"] == [] and detail["total_length_mm"] == 0


async def test_only_free_pieces_can_be_reserved(client, worker, receive):
    _, headers = worker
    first, second = await make_order(client, headers), await make_order(client, headers)
    (pipe,) = await receive(3000)
    await reserve(client, headers, pipe["id"], first["id"])

    response = await client.post(
        f"/stock-items/{pipe['id']}/assign", json={"order_id": second["id"]}, headers=headers
    )
    assert response.status_code == 400
    assert (await item(client, headers, pipe["id"]))["order"]["id"] == first["id"]


@pytest.mark.parametrize("status", ["done", "cancelled"])
async def test_closed_order_cannot_take_pieces(client, worker, receive, status):
    _, headers = worker
    order = await make_order(client, headers)
    await close(client, headers, order["id"], status)
    (pipe,) = await receive(3000)

    response = await client.post(
        f"/stock-items/{pipe['id']}/assign", json={"order_id": order["id"]}, headers=headers
    )
    assert response.status_code == 400
    assert (await item(client, headers, pipe["id"]))["status"] == "in_stock"


async def test_in_progress_order_still_takes_pieces(client, worker, receive):
    _, headers = worker
    order = await make_order(client, headers)
    await close(client, headers, order["id"], "in_progress")
    (pipe,) = await receive(3000)
    reserved = await reserve(client, headers, pipe["id"], order["id"])
    assert reserved["status"] == "reserved"


async def test_reserving_for_a_missing_order_is_404(client, worker, receive):
    _, headers = worker
    (pipe,) = await receive(3000)
    response = await client.post(
        f"/stock-items/{pipe['id']}/assign", json={"order_id": 999}, headers=headers
    )
    assert response.status_code == 404
    assert (await item(client, headers, pipe["id"]))["status"] == "in_stock"


async def test_release_returns_a_piece_to_free_stock(client, worker, receive):
    _, headers = worker
    order = await make_order(client, headers)
    (pipe,) = await receive(3000)
    await reserve(client, headers, pipe["id"], order["id"])

    response = await client.post(f"/stock-items/{pipe['id']}/release", headers=headers)

    assert response.status_code == 200
    assert response.json()["status"] == "in_stock"
    assert response.json()["order"] is None
    detail = (await client.get(f"/orders/{order['id']}", headers=headers)).json()
    assert detail["items"] == []


async def test_only_a_reserved_piece_can_be_released(client, worker, receive):
    _, headers = worker
    (pipe,) = await receive(3000)
    response = await client.post(f"/stock-items/{pipe['id']}/release", headers=headers)
    assert response.status_code == 400


async def test_released_piece_can_be_reserved_again(client, worker, receive):
    _, headers = worker
    first, second = await make_order(client, headers), await make_order(client, headers)
    (pipe,) = await receive(3000)
    await reserve(client, headers, pipe["id"], first["id"])
    await client.post(f"/stock-items/{pipe['id']}/release", headers=headers)

    again = await reserve(client, headers, pipe["id"], second["id"])
    assert again["order"]["id"] == second["id"]


# --- Closing an order ---

async def test_done_marks_reserved_pieces_as_used_and_journals_them(client, admin, worker, receive):
    user, headers = worker
    order = await make_order(client, headers)
    a, b, free = await receive(3000, count=3)
    await reserve(client, headers, a["id"], order["id"])
    await reserve(client, headers, b["id"], order["id"])

    await close(client, headers, order["id"], "done")

    assert (await item(client, headers, a["id"]))["status"] == "used"
    assert (await item(client, headers, b["id"]))["status"] == "used"
    assert (await item(client, headers, free["id"]))["status"] == "in_stock"

    journal = (
        await client.get("/activity/", params={"action": "use"}, headers=admin[1])
    ).json()
    assert journal["total"] == 2
    assert {e["user"]["id"] for e in journal["items"]} == {user.id}


async def test_done_keeps_used_pieces_linked_to_the_order(client, worker, receive):
    _, headers = worker
    order = await make_order(client, headers)
    (pipe,) = await receive(3000)
    await reserve(client, headers, pipe["id"], order["id"])
    await close(client, headers, order["id"], "done")

    detail = (await client.get(f"/orders/{order['id']}", headers=headers)).json()
    assert [i["status"] for i in detail["items"]] == ["used"]
    assert detail["total_length_mm"] == 3000


async def test_cancel_returns_reserved_pieces_to_stock(client, admin, worker, receive):
    _, headers = worker
    order = await make_order(client, headers)
    (pipe,) = await receive(3000)
    await reserve(client, headers, pipe["id"], order["id"])

    await close(client, headers, order["id"], "cancelled")

    back = await item(client, headers, pipe["id"])
    assert back["status"] == "in_stock" and back["order"] is None
    journal = (await client.get("/activity/", params={"action": "use"}, headers=admin[1])).json()
    assert journal["total"] == 0


async def test_cancel_does_not_touch_pieces_already_used(client, worker, receive):
    """A piece used individually stays used when the order is later cancelled."""
    _, headers = worker
    order = await make_order(client, headers)
    used, reserved = await receive(3000, count=2)
    await reserve(client, headers, used["id"], order["id"])
    await reserve(client, headers, reserved["id"], order["id"])
    assert (await client.post(f"/stock-items/{used['id']}/use", headers=headers)).status_code == 200

    await close(client, headers, order["id"], "cancelled")

    assert (await item(client, headers, used["id"]))["status"] == "used"
    assert (await item(client, headers, reserved["id"]))["status"] == "in_stock"


async def test_closing_twice_does_not_journal_twice(client, admin, worker, receive):
    _, headers = worker
    order = await make_order(client, headers)
    (pipe,) = await receive(3000)
    await reserve(client, headers, pipe["id"], order["id"])

    await close(client, headers, order["id"], "done")
    await close(client, headers, order["id"], "done")

    journal = (await client.get("/activity/", params={"action": "use"}, headers=admin[1])).json()
    assert journal["total"] == 1


# --- A closed order is final ---

async def test_done_order_cannot_be_reopened(client, worker, receive):
    _, headers = worker
    order = await make_order(client, headers)
    (pipe,) = await receive(3000)
    await reserve(client, headers, pipe["id"], order["id"])
    await close(client, headers, order["id"], "done")

    response = await client.patch(f"/orders/{order['id']}", json={"status": "new"}, headers=headers)
    assert response.status_code == 400


async def test_cancelled_order_cannot_be_marked_done(client, worker):
    _, headers = worker
    order = await make_order(client, headers)
    await close(client, headers, order["id"], "cancelled")

    response = await client.patch(f"/orders/{order['id']}", json={"status": "done"}, headers=headers)
    assert response.status_code == 400


async def test_reopening_leaves_the_order_and_its_pieces_unchanged(client, worker, receive):
    _, headers = worker
    order = await make_order(client, headers)
    (pipe,) = await receive(3000)
    await reserve(client, headers, pipe["id"], order["id"])
    await close(client, headers, order["id"], "done")

    await client.patch(f"/orders/{order['id']}", json={"status": "new", "note": "x"}, headers=headers)

    detail = (await client.get(f"/orders/{order['id']}", headers=headers)).json()
    assert detail["status"] == "done" and detail["note"] is None
    assert [i["status"] for i in detail["items"]] == ["used"]


@pytest.mark.parametrize("status", ["done", "cancelled"])
async def test_closed_order_details_can_still_be_corrected(client, worker, status):
    _, headers = worker
    order = await make_order(client, headers)
    await close(client, headers, order["id"], status)

    response = await client.patch(f"/orders/{order['id']}", json={"note": "адрес уточнён"}, headers=headers)

    assert response.status_code == 200
    assert response.json()["note"] == "адрес уточнён" and response.json()["status"] == status


async def test_active_order_moves_freely_between_new_and_in_progress(client, worker):
    _, headers = worker
    order = await make_order(client, headers)
    assert (await close(client, headers, order["id"], "in_progress"))["status"] == "in_progress"
    assert (await close(client, headers, order["id"], "new"))["status"] == "new"
