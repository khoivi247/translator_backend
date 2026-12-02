from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str = "KhoiVidev API"
    debug: bool = False
    secret_key: str = "dev-secret-change-me"
    access_token_expire_minutes: int = 60 * 24 * 7
    reset_token_expire_minutes: int = 30

    turso_database_url: str = ""
    turso_auth_token: str = ""
    database_driver: str = "auto"
    local_database_path: str = "local.db"
    auto_init_db: bool = True

    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "http://localhost:3000,http://127.0.0.1:3000"
    )
    admin_username: str = ""
    admin_email: str = ""
    admin_password: str = ""
    google_client_id: str = ""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def is_remote(self) -> bool:
        url = (self.turso_database_url or "").strip()
        return url.startswith(("libsql://", "turso://", "https://", "wss://"))

    @property
    def resolved_driver(self) -> str:
        driver = (self.database_driver or "auto").strip().lower()
        if driver and driver != "auto":
            return driver
        if not self.is_remote:
            return "sqlite"
        if self.turso_database_url.startswith("turso://"):
            return "turso_serverless"
        return "libsql"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def local_database_file(self) -> Path:
        path = Path(self.local_database_path)
        return path if path.is_absolute() else BASE_DIR / path


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
