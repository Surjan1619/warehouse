"""Settings: the server must not start with a JWT secret that can be guessed."""
import secrets

import pytest
from pydantic import ValidationError

from app.core.config import MIN_JWT_SECRET_LENGTH, Settings


def make(secret: str) -> Settings:
    # _env_file=None: only what is passed here counts, not the real .env
    return Settings(_env_file=None, DATABASE_URL="postgresql+asyncpg://u:p@db/x", JWT_SECRET=secret)


@pytest.mark.parametrize(
    "secret",
    [
        "change-me",  # the placeholder from .env.example
        "abc1234",  # 7 characters
        "x" * (MIN_JWT_SECRET_LENGTH - 1),
        "a" * 64,  # long, but not random
        "ab" * 40,
    ],
)
def test_weak_secrets_are_refused(secret):
    with pytest.raises(ValidationError):
        make(secret)


def test_a_random_secret_is_accepted():
    secret = secrets.token_urlsafe(48)
    assert make(secret).JWT_SECRET == secret


def test_the_running_server_has_a_strong_secret():
    from app.core.config import settings

    assert len(settings.JWT_SECRET) >= MIN_JWT_SECRET_LENGTH


def test_a_login_lasts_one_shift(monkeypatch):
    """Owner's decision 26.11.2026: 12 hours, so nobody is logged out in the middle of a shift."""
    monkeypatch.delenv("ACCESS_TOKEN_EXPIRE_MINUTES", raising=False)
    assert make(secrets.token_urlsafe(48)).ACCESS_TOKEN_EXPIRE_MINUTES == 720


@pytest.mark.parametrize("minutes", [0, -5, 7 * 24 * 60 + 1])
def test_an_unreasonable_lifetime_is_refused(minutes):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None, DATABASE_URL="postgresql+asyncpg://u:p@db/x",
            JWT_SECRET=secrets.token_urlsafe(48), ACCESS_TOKEN_EXPIRE_MINUTES=minutes,
        )
