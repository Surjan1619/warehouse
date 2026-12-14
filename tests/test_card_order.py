"""Every worker keeps their own order of the assembly cards on the server."""
import pytest

URL = "/assemblies/card-order"


async def test_without_an_order_the_program_order_is_used(client, worker):
    _, headers = worker
    response = await client.get(URL, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"keys": []}


async def test_the_order_is_kept_and_read_back(client, worker):
    _, headers = worker
    saved = await client.put(URL, json={"keys": ["t3", "m12", "t0", "m5"]}, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"keys": ["t3", "m12", "t0", "m5"]}
    assert (await client.get(URL, headers=headers)).json() == {"keys": ["t3", "m12", "t0", "m5"]}


async def test_every_worker_has_their_own_order(client, worker, make_user):
    _, first = worker
    _, second = await make_user("second-worker")
    await client.put(URL, json={"keys": ["m1", "m2"]}, headers=first)
    await client.put(URL, json={"keys": ["m2", "m1"]}, headers=second)
    assert (await client.get(URL, headers=first)).json()["keys"] == ["m1", "m2"]
    assert (await client.get(URL, headers=second)).json()["keys"] == ["m2", "m1"]


async def test_a_key_given_twice_counts_once(client, worker):
    _, headers = worker
    saved = await client.put(URL, json={"keys": ["m1", "t2", "m1"]}, headers=headers)
    assert saved.json() == {"keys": ["m1", "t2"]}


async def test_an_empty_order_goes_back_to_the_program_order(client, worker):
    _, headers = worker
    await client.put(URL, json={"keys": ["m1"]}, headers=headers)
    assert (await client.put(URL, json={"keys": []}, headers=headers)).json() == {"keys": []}
    assert (await client.get(URL, headers=headers)).json() == {"keys": []}


@pytest.mark.parametrize("key", ["x1", "m", "m-1", "M1", "m1 ", "m12345678901", "customer"])
async def test_unknown_keys_are_refused(client, worker, key):
    _, headers = worker
    response = await client.put(URL, json={"keys": ["m1", key]}, headers=headers)
    assert response.status_code == 422
    assert (await client.get(URL, headers=headers)).json() == {"keys": []}


async def test_too_many_keys_are_refused(client, worker):
    _, headers = worker
    response = await client.put(URL, json={"keys": [f"m{i}" for i in range(501)]}, headers=headers)
    assert response.status_code == 422


async def test_the_order_needs_a_login(client):
    assert (await client.get(URL)).status_code == 401
    assert (await client.put(URL, json={"keys": []})).status_code == 401


async def test_an_assembly_id_still_works_next_to_it(client, worker):
    _, headers = worker
    assert (await client.get("/assemblies/999999", headers=headers)).status_code == 404
