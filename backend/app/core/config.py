from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Environment-driven config designed for both self-hosted and cloud hosting."""

    model_config = SettingsConfigDict(env_prefix="TONESCRIPT_", env_file=".env", extra="ignore")

    app_name: str = "ToneScript"
    app_version: str = "0.1.0"
    env: str = "development"

    # Auth: "none" for single-user self-hosted; swap to "jwt" or "oauth" for hosted cloud
    auth_mode: str = "none"
    default_user_id: str = "local"
    jwt_secret: str = "change-me-in-production"

    # Database: SQLite default for zero-config self-hosting; Postgres URL for hosted mode
    data_dir: Path = ROOT_DIR / "data"
    database_url: str = ""
    presets_path: Path = ROOT_DIR / "presets" / "contexts.json"
    models_dir: Path = ROOT_DIR / "models"
    frontend_dist_dir: Path = ROOT_DIR / "frontend" / "dist"

    # Storage: "local" for self-hosted; extend with "s3" / "gcs" / "r2" for cloud
    storage_backend: str = "local"

    # Engines
    tts_backend: str = "auto"  # auto | kokoro | espeak | synth
    asr_backend: str = "auto"  # auto | tinyasr
    acestep_api_url: str = ""  # Optional remote/local GPU ACE-Step 1.5 server URL
    acestep_api_key: str = ""

    # Limits (safety for self-hosted and future multi-tenant hosting)
    max_upload_bytes: int = 5 * 1024 * 1024  # 5 MB text uploads
    max_audio_upload_bytes: int = 25 * 1024 * 1024  # 25 MB audio uploads
    max_script_chars: int = 120_000
    max_segments: int = 400
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000"

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.data_dir / 'tonescript.db').resolve()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "storage").mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "cache").mkdir(parents=True, exist_ok=True)
    return settings
