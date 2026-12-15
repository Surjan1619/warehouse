from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Tokens are signed with HS256: a short secret can be guessed offline from any
# issued token, and then a token of any user, an admin too, can be forged.
MIN_JWT_SECRET_LENGTH = 32
# Placeholders that must never sign real tokens
PLACEHOLDER_SECRETS = {"change-me", "changeme", "secret", "jwt-secret"}


class Settings(BaseSettings):
    """
    Application settings configuration using pydantic-settings.
    Environment variables are automatically loaded from a .env file.
    """
    DATABASE_URL: str
    JWT_SECRET: str = Field(min_length=MIN_JWT_SECRET_LENGTH)
    ALGORITHM: str = "HS256"
    # One working shift: workers are not sent back to the login page during the day (owner, 26.11.2026)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(720, ge=1, le=7 * 24 * 60)
    # Write every SQL statement to the log: handy while developing, noise in production
    SQL_ECHO: bool = True
    # The warehouse's time zone as an offset from UTC (Asia/Yerevan, no summer time).
    # "Today" for undoing one's own actions starts at local midnight.
    WORK_UTC_OFFSET_HOURS: int = Field(4, ge=-12, le=14)

    # Configure Pydantic to look for .env file and ignore extra variables
    model_config = SettingsConfigDict(env_file=".env", extra='ignore')

    @field_validator("JWT_SECRET")
    @classmethod
    def not_a_placeholder(cls, value: str) -> str:
        if value.strip().lower() in PLACEHOLDER_SECRETS or len(set(value)) < 8:
            raise ValueError("JWT_SECRET must be a random value; generate one with "
                             "python3 -c \"import secrets; print(secrets.token_urlsafe(48))\"")
        return value

# Global settings instance for application-wide access
settings = Settings()
