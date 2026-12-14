"""Customers: kept once, found again by phone or name, required to finish an assembly."""
import pytest
from sqlalchemy import select

from app.models.Alchemy_models import ActivityEvent

from app.repo.customers import normalize_phone
from tests.test_assemblies import finish, make_product, new_customer


@pytest.mark.parametrize(
    "typed",
    ["+374 91 12-34-56", "00374 91 123456", "(091) 12 34 56", "091123456", "374911234 56"],
)
def test_one_number_written_in_different_ways_is_one(typed):
    assert normalize_phone(typed) == "091123456"


@pytest.mark.parametrize("typed", ["", "12345", "+", "1" * 16])
def test_a_phone_that_is_too_short_or_long_is_refused(typed):
    with pytest.raises(Exception):
        normalize_phone(typed)


async def test_create_and_read_a_customer(client, worker):
    _, headers = worker
    body = {"kind": "company", "name": "  ООО Ворота  ", "phone": "+374 10 55-66-77", "address": "Ереван, Комитаса 5", "note": "звонить после 10"}
    response = await client.post("/customers/", json=body, headers=headers)
    assert response.status_code == 201, response.text
    customer = response.json()
    assert (customer["kind"], customer["name"], customer["phone"]) == ("company", "ООО Ворота", "010556677")
    assert customer["created_at"].endswith("+00:00")
    assert (await client.get(f"/customers/{customer['id']}", headers=headers)).json() == customer


async def test_the_same_phone_twice_is_refused(client, worker):
    _, headers = worker
    await new_customer(client, headers, phone="091 11 22 33")
    again = await client.post(
        "/customers/", json={"name": "Другой", "phone": "+374 91 112233", "address": "Гюмри"}, headers=headers
    )
    assert again.status_code == 409
    assert again.json()["detail"] == "A customer with this phone already exists"


@pytest.mark.parametrize(
    "body",
    [
        {"phone": "091000000", "address": "Ереван"},  # no name
        {"name": "Арам", "address": "Ереван"},  # no phone
        {"name": "Арам", "phone": "091000000"},  # no address
        {"name": "   ", "phone": "091000000", "address": "Ереван"},  # only spaces
        {"name": "Арам", "phone": "091000000", "address": "Ереван", "kind": "shop"},
        {"name": "Арам", "phone": "12", "address": "Ереван"},
    ],
)
async def test_required_fields_are_checked(client, worker, body):
    _, headers = worker
    assert (await client.post("/customers/", json=body, headers=headers)).status_code == 422


async def test_find_by_part_of_the_phone_in_any_spelling_or_by_name(client, worker):
    _, headers = worker
    aram = await new_customer(client, headers, name="Арам Петросян", phone="091123456")
    await new_customer(client, headers, name="ООО Ворота", phone="010556677", kind="company")

    def names(response):
        return [c["name"] for c in response.json()]

    assert names(await client.get("/customers/?q=1234", headers=headers)) == ["Арам Петросян"]
    assert names(await client.get("/customers/?q=%2B374 91 12", headers=headers)) == ["Арам Петросян"]
    assert names(await client.get("/customers/?q=ворот", headers=headers)) == ["ООО Ворота"]
    assert names(await client.get("/customers/?q=нет такого", headers=headers)) == []
    # Without a query: the latest first
    assert names(await client.get("/customers/", headers=headers)) == ["ООО Ворота", "Арам Петросян"]
    assert aram["id"]


async def test_correct_a_customer(client, worker):
    _, headers = worker
    customer = await new_customer(client, headers, phone="091000111")
    other = await new_customer(client, headers, phone="091000222")

    moved = await client.patch(f"/customers/{customer['id']}", json={"address": "Ванадзор"}, headers=headers)
    assert moved.status_code == 200, moved.text
    assert (moved.json()["address"], moved.json()["name"]) == ("Ванадзор", customer["name"])

    taken = await client.patch(f"/customers/{customer['id']}", json={"phone": other["phone"]}, headers=headers)
    assert taken.status_code == 409
    emptied = await client.patch(f"/customers/{customer['id']}", json={"name": None}, headers=headers)
    assert emptied.status_code == 422
    assert (await client.patch("/customers/999999", json={"note": "x"}, headers=headers)).status_code == 404


async def test_customers_need_a_login(client):
    assert (await client.get("/customers/")).status_code == 401


async def test_an_assembly_is_made_for_a_customer(client, worker, sessions):
    _, headers = worker
    motor = await make_product(client, headers, quantity=2)
    customer = await new_customer(client, headers, name="Арам Петросян", phone="091123456")

    response = await finish(client, headers, products=[{"product_id": motor["id"], "quantity": 1}], customer_id=customer["id"])
    assert response.status_code == 201, response.text
    assert response.json()["customer"] == {
        "id": customer["id"], "kind": "person", "name": "Арам Петросян", "phone": "091123456", "address": customer["address"],
    }
    listed = (await client.get("/assemblies/", headers=headers)).json()
    assert listed[0]["customer"]["name"] == "Арам Петросян"

    # The journal keeps the customer as text
    async with sessions() as db:
        entry = await db.scalar(select(ActivityEvent).where(ActivityEvent.action == "assemble"))
    assert entry.details["customer"] == {"name": "Арам Петросян", "phone": "091123456"}


async def test_an_assembly_without_a_customer_is_refused(client, worker):
    _, headers = worker
    motor = await make_product(client, headers, quantity=2)
    body = {"client_key": "x" * 16, "products": [{"product_id": motor["id"], "quantity": 1}]}
    assert (await client.post("/assemblies/", json=body, headers=headers)).status_code == 422
    unknown = await finish(client, headers, products=[{"product_id": motor["id"], "quantity": 1}], customer_id=999999)
    assert unknown.status_code == 404
    # Nothing was taken
    assert (await client.get("/products/", headers=headers)).json()[0]["quantity"] == 2
