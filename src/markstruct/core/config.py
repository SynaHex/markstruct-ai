"""Central runtime configuration loaded from environment variables."""

from __future__ import annotations

from pydantic import BaseModel, Field
import os


class AppSettings(BaseModel):
    """Typed application settings with safe local-first defaults."""

    env: str = Field(default="development")
    log_level: str = Field(default="INFO")

    # Security & limits
    max_file_size_mb: int = Field(default=50, ge=1, le=500)
    max_batch_files: int = Field(default=25, ge=1, le=200)
    max_decompressed_ratio: int = Field(default=100, ge=1, le=1000)
    max_decompressed_size_mb: int = Field(default=200, ge=1, le=2000)
    allow_url_fetch: bool = Field(default=False)
    url_timeout_seconds: int = Field(default=15, ge=1, le=60)

    # Defaults
    default_mode: str = Field(default="preserve")
    default_profile: str = Field(default="gfm")

    # Optional AI layer (strictly disabled by default)
    ai_enabled: bool = Field(default=False)
    ai_provider: str = Field(default="ollama")
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="llama3.2")

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def max_decompressed_size_bytes(self) -> int:
        return self.max_decompressed_size_mb * 1024 * 1024

    @classmethod
    def from_env(cls) -> AppSettings:
        """Build settings from MARKSTRUCT_* environment variables."""

        def _bool(name: str, default: bool) -> bool:
            raw = os.getenv(name)
            if raw is None:
                return default
            return raw.strip().lower() in {"1", "true", "yes", "on"}

        def _int(name: str, default: int) -> int:
            raw = os.getenv(name)
            if raw is None:
                return default
            try:
                return int(raw)
            except ValueError:
                return default

        return cls(
            env=os.getenv("MARKSTRUCT_ENV", "development"),
            log_level=os.getenv("MARKSTRUCT_LOG_LEVEL", "INFO"),
            max_file_size_mb=_int("MARKSTRUCT_MAX_FILE_SIZE_MB", 50),
            max_batch_files=_int("MARKSTRUCT_MAX_BATCH_FILES", 25),
            max_decompressed_ratio=_int("MARKSTRUCT_MAX_DECOMPRESSED_RATIO", 100),
            max_decompressed_size_mb=_int("MARKSTRUCT_MAX_DECOMPRESSED_SIZE_MB", 200),
            allow_url_fetch=_bool("MARKSTRUCT_ALLOW_URL_FETCH", False),
            url_timeout_seconds=_int("MARKSTRUCT_URL_TIMEOUT_SECONDS", 15),
            default_mode=os.getenv("MARKSTRUCT_DEFAULT_MODE", "preserve"),
            default_profile=os.getenv("MARKSTRUCT_DEFAULT_PROFILE", "gfm"),
            ai_enabled=_bool("MARKSTRUCT_AI_ENABLED", False),
            ai_provider=os.getenv("MARKSTRUCT_AI_PROVIDER", "ollama"),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2"),
        )
