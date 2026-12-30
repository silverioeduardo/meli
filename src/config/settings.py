"""Configuração central do MVP. Segredos vêm só de variáveis de ambiente."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    log_level: str = "INFO"
    log_json: bool = True

    meli_site_id: str = "MLB"
    meli_api_base_url: str = "https://api.mercadolibre.com"
    meli_auth_base_url: str = "https://auth.mercadolivre.com.br"
    meli_client_id: str = ""
    meli_client_secret: str = ""
    meli_redirect_uri: str = "https://localhost/callback"
    meli_access_token: str = ""
    meli_refresh_token: str = ""
    meli_token_store_path: Path = ROOT_DIR / "data/local/meli_tokens.json"
    meli_http_timeout_seconds: float = 20
    meli_max_retries: int = Field(default=4, ge=1, le=8)
    meli_search_page_size: int = Field(default=20, ge=1, le=50)

    database_path: Path = ROOT_DIR / "data/local/copilot.sqlite"
    watchlist_path: Path = ROOT_DIR / "data/seed/watchlist_example.json"

    # Premissas iniciais. O sócio deve substituir pelos números reais da operação.
    default_tax_pct: float = 8
    default_commission_pct: float = 13
    default_fixed_fee: float = 0
    default_target_margin_pct: float = 20
    default_min_margin_pct: float = 8
    default_listing_type_id: str = "gold_special"

    def resolve_path(self, path: Path) -> Path:
        return path if path.is_absolute() else ROOT_DIR / path


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.meli_token_store_path = settings.resolve_path(settings.meli_token_store_path)
    settings.database_path = settings.resolve_path(settings.database_path)
    settings.watchlist_path = settings.resolve_path(settings.watchlist_path)
    return settings
