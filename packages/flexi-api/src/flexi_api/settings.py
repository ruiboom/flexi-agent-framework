from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    OLLAMA_HOST: str = "http://localhost:11434"
    DEFAULT_MODEL: str = "llama3.1:8b-instruct"
    DB_PATH: Path = Field(default_factory=lambda: REPO_ROOT / "data" / "flexi.db")
    WORKSPACE_DIR: Path = Field(default_factory=lambda: REPO_ROOT / "data" / "workspaces")
    WORKFLOWS_DIR: Path = Field(default_factory=lambda: REPO_ROOT / "workflows")
    API_HOST: str = "127.0.0.1"
    API_PORT: int = 8000
    WEB_PORT: int = 3000
    LOG_LEVEL: str = "INFO"


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
