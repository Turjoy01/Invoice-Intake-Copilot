from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    accounting_url: str = "http://127.0.0.1:8080"
    accounting_api_key: str = "demo-key-1234"
    data_dir: Path = ROOT / "data"
    samples_dir: Path = ROOT / "invoices"
    web_dist: Path = ROOT / "web" / "dist"
    max_concurrent_extractions: int = 3
    duplicate_window_days: int = 7

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "extraction_cache"

    @property
    def golden_dir(self) -> Path:
        return self.data_dir / "golden"


@lru_cache
def get_settings() -> Settings:
    return Settings()
