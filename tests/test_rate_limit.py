"""Limits on password guessing: the login and the password before clearing the database."""
from app.core import rate_limit
from app.core.rate_limit import FailureLimiter
from tests.conftest import TEST_PASSWORD


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_limiter_blocks_after_the_limit_and_lets_go_after_the_window():
    clock = Clock()
    limiter = FailureLimiter(3, window_seconds=60, clock=clock)
    assert [limiter.hit("a") for _ in range(3)] == [0, 0, 0]
    assert limiter.hit("a") == 60
    assert limiter.hit("b") == 0  # other keys are not affected
    clock.now += 59.5
    assert limiter.hit("a") == 1
    clock.now += 0.5
    assert limiter.hit("a") == 0


def test_limiter_window_slides_and_refused_attempts_do_not_count():
    clock = Clock()
    limiter = FailureLimiter(2, window_seconds=60, clock=clock)
    limiter.hit("a")
    clock.now += 30
    limiter.hit("a")
    for _ in range(5):
        assert limiter.hit("a") == 30  # refused tries do not push the pause further
    clock.now += 30
    assert limiter.hit("a") == 0  # the first try has expired, the second still counts
    assert limiter.hit("a") == 30


def test_limiter_undo_and_reset():
    limiter = FailureLimiter(2, window_seconds=60, clock=Clock())
    limiter.hit("a")
    limiter.hit("a")
    limiter.undo("a")
    assert limiter.hit("a") == 0
    limiter.reset("a")
    assert limiter.hit("a") == 0 and limiter.hit("a") == 0
    limiter.undo("unknown")  # nothing to take back is fine


def test_limiter_forgets_expired_keys_when_many_pile_up(monkeypatch):
    monkeypatch.setattr(rate_limit, "MAX_KEYS", 3)
    clock = Clock()
    limiter = FailureLimiter(5, window_seconds=60, clock=clock)
    for key in "abc":
        limiter.hit(key)
    clock.now += 61
    limiter.hit("d")
    assert set(limiter._attempts) == {"d"}


async def login(client, username, password):
    return await client.post("/auth/login", data={"username": username, "password": password})


async def test_login_is_paused_after_five_failures(client, worker):
    for _ in range(rate_limit.LOGIN_MAX_FAILURES):
        assert (await login(client, "worker", "wrong-password")).status_code == 400
    # Even the right password is not checked during the pause
    blocked = await login(client, "Worker ", TEST_PASSWORD)
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == rate_limit.TOO_MANY
    assert 0 < int(blocked.headers["Retry-After"]) <= rate_limit.WINDOW_SECONDS


async def test_unknown_names_are_paused_the_same_way(client):
    for _ in range(rate_limit.LOGIN_MAX_FAILURES):
        assert (await login(client, "nobody", "wrong-password")).status_code == 400
    assert (await login(client, "nobody", "wrong-password")).status_code == 429


async def test_pause_ends_after_the_window(client, worker, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(rate_limit.login_by_name, "clock", clock)
    monkeypatch.setattr(rate_limit.login_by_ip, "clock", clock)
    for _ in range(rate_limit.LOGIN_MAX_FAILURES):
        await login(client, "worker", "wrong-password")
    assert (await login(client, "worker", TEST_PASSWORD)).status_code == 429
    clock.now += rate_limit.WINDOW_SECONDS
    assert (await login(client, "worker", TEST_PASSWORD)).status_code == 200


async def test_right_password_forgives_earlier_mistakes(client, worker):
    for _ in range(rate_limit.LOGIN_MAX_FAILURES - 1):
        await login(client, "worker", "wrong-password")
    assert (await login(client, "worker", TEST_PASSWORD)).status_code == 200
    for _ in range(rate_limit.LOGIN_MAX_FAILURES - 1):
        assert (await login(client, "worker", "wrong-password")).status_code == 400
    assert (await login(client, "worker", TEST_PASSWORD)).status_code == 200


async def test_one_name_paused_does_not_lock_out_others(client, admin, worker):
    for _ in range(rate_limit.LOGIN_MAX_FAILURES):
        await login(client, "admin", "wrong-password")
    assert (await login(client, "admin", TEST_PASSWORD)).status_code == 429
    assert (await login(client, "worker", TEST_PASSWORD)).status_code == 200


async def test_many_names_from_one_address_are_paused(client, worker):
    for i in range(rate_limit.LOGIN_IP_MAX_FAILURES):
        assert (await login(client, f"user{i}", "wrong-password")).status_code == 400
    assert (await login(client, "worker", TEST_PASSWORD)).status_code == 429


async def test_clear_password_is_paused_after_five_failures(client, admin):
    headers = admin[1]
    body = {"password": "not-the-password", "stock": True}
    for _ in range(rate_limit.CLEAR_MAX_FAILURES):
        assert (await client.post("/maintenance/clear", json=body, headers=headers)).status_code == 403
    right = {"password": TEST_PASSWORD, "stock": True}
    blocked = await client.post("/maintenance/clear", json=right, headers=headers)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


async def test_clear_mistakes_are_forgiven_by_the_right_password(client, admin):
    headers = admin[1]
    wrong = {"password": "not-the-password", "stock": True}
    for _ in range(rate_limit.CLEAR_MAX_FAILURES - 1):
        await client.post("/maintenance/clear", json=wrong, headers=headers)
    # Right password, but nothing chosen: refused for another reason, mistakes still forgiven
    assert (await client.post("/maintenance/clear", json={"password": TEST_PASSWORD}, headers=headers)).status_code == 422
    for _ in range(rate_limit.CLEAR_MAX_FAILURES - 1):
        assert (await client.post("/maintenance/clear", json=wrong, headers=headers)).status_code == 403
    assert (await client.post("/maintenance/clear", json={"password": TEST_PASSWORD, "journal": True}, headers=headers)).status_code == 200


async def test_short_passwords_are_refused(client, admin, worker):
    headers = admin[1]
    short = "a" * 9
    response = await client.post("/users/", json={"username": "petr", "password": short}, headers=headers)
    assert response.status_code == 422
    ok = await client.post("/users/", json={"username": "petr", "password": "a" * 10}, headers=headers)
    assert ok.status_code == 201
    user_id = ok.json()["id"]
    assert (await client.patch(f"/users/{user_id}", json={"password": short}, headers=headers)).status_code == 422
