from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .domain import ModelConfig


ROOT = Path(__file__).resolve().parents[1]
PROMPT_VERSION = "2026-12-01.1"
DEFAULT_MODEL = "google_genai:gemini-3.5-flash-lite"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_path: Path = ROOT / "data" / "negotiations.sqlite3"
    llm_model: str = DEFAULT_MODEL
    google_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    llm_max_tokens: int = Field(default=8192, ge=256)
    llm_timeout: float = Field(default=60, gt=0, le=180)
    llm_attempts: int = Field(default=2, ge=1, le=5)

    @field_validator("database_path")
    @classmethod
    def project_path(cls, value: Path) -> Path:
        return ROOT / value

    @field_validator("llm_model")
    @classmethod
    def provider_prefix(cls, value: str) -> str:
        provider, sep, model = value.partition(":")
        if not sep or not provider.strip() or not model.strip():
            raise ValueError("Ustaw LLM_MODEL w formacie dostawca:model.")
        return value

    def generation(self) -> ModelConfig:
        return ModelConfig(
            model=self.llm_model,
            temperature=None if self.llm_model == DEFAULT_MODEL else self.llm_temperature,
            max_tokens=self.llm_max_tokens,
            timeout=self.llm_timeout,
            attempts=self.llm_attempts,
            prompt_version=PROMPT_VERSION,
        )
