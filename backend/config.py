from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

FIELDS = (
    "summary",
    "description",
    "category",
    "subcategory",
    "application",
    "environment",
    "affected_asset",
    "error_message",
    "impact",
    "urgency",
    "priority",
)
INPUT_FIELDS = FIELDS[:-1]
MODELS = {"tiny", "base", "small", "medium", "large-v2", "large-v3"}


class Schema(BaseModel, extra="forbid"):
    required: list[
        Literal[
            "summary",
            "description",
            "category",
            "subcategory",
            "application",
            "environment",
            "affected_asset",
            "error_message",
            "impact",
            "urgency",
        ]
    ] = [
        "summary",
        "description",
        "application",
    ]
    options: dict[str, list[str]] = {
        "category": ["Access", "Network", "Software", "Hardware"],
        "environment": ["Production", "Staging", "Development", "Test"],
        "impact": ["Low", "Medium", "High"],
        "urgency": ["Low", "Medium", "High"],
    }
    priority_rules: dict[str, str] = {
        "High/High": "P1",
        "High/Medium": "P2",
        "Medium/High": "P2",
        "Medium/Medium": "P3",
        "Low/Low": "P4",
    }

    @field_validator("options")
    @classmethod
    def valid_options(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        if any(
            k not in INPUT_FIELDS
            or not choices
            or len(choices) > 100
            or any(not v.strip() or len(v) > 255 for v in choices)
            for k, choices in value.items()
        ):
            raise ValueError("Invalid field options")
        return value

    @field_validator("priority_rules")
    @classmethod
    def valid_rules(cls, value: dict[str, str]) -> dict[str, str]:
        if any(
            k.count("/") != 1
            or not all(v.strip() for v in k.split("/"))
            or not v.strip()
            or len(v) > 255
            for k, v in value.items()
        ):
            raise ValueError("Use impact/urgency keys and nonempty priority values")
        return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="VTT_",
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,
    )
    data_dir: Path = Path("data")
    model: str = "small"
    device: Literal["cpu", "cuda"] = "cpu"
    compute_type: Literal["int8", "float16", "int8_float16", "float32"] = "int8"
    speech_profile: Literal["standard", "bounded"] = "standard"
    max_audio_seconds: int = Field(120, ge=2, le=600)
    max_upload_bytes: int = Field(15 * 1024 * 1024, ge=16_384, le=50 * 1024 * 1024)
    process_seconds: int = Field(240, ge=5, le=1800)
    workers: int = Field(1, ge=1, le=4)
    draft_retention_days: int = Field(7, ge=0, le=3650)
    audio_retention_hours: int = Field(0, ge=0, le=168)
    external_enabled: bool = False
    allowed_hosts: str = ""
    integrations_file: Path | None = None
    schema_file: Path | None = None
    ollama_model: str | None = Field(None, max_length=120)
    ollama_port: int = Field(11434, ge=1024, le=65535)
    api_token: SecretStr | None = None

    @field_validator("api_token")
    @classmethod
    def token_length(cls, value: SecretStr | None) -> SecretStr | None:
        if value and len(value.get_secret_value()) < 32:
            raise ValueError("Use at least 32 characters")
        return value

    @field_validator("model")
    @classmethod
    def supported_model(cls, value: str) -> str:
        if value not in MODELS and not Path(value).is_dir():
            raise ValueError("Select a supported multilingual model or a local model directory")
        return value

    @property
    def allowlist(self) -> set[str]:
        return {host.strip().lower() for host in self.allowed_hosts.split(",") if host.strip()}

    def ticket_schema(self) -> Schema:
        if self.schema_file:
            return Schema.model_validate_json(self.schema_file.read_text(encoding="utf-8"))
        return Schema()
