"""Settings loaded from the environment / .env file.

Keys are typed as SecretStr so that printing or logging a Settings object shows
'**********' instead of the value. Call .get_secret_value() only at the point
where a key is handed to a client.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    alpaca_key_id: SecretStr | None = None
    alpaca_secret_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    data_dir: Path = PROJECT_ROOT / "data"

    @property
    def duckdb_path(self) -> Path:
        return self.data_dir / "meridian.duckdb"


@lru_cache
def get_settings() -> Settings:
    return Settings()
