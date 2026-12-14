"""Validated local configuration. API keys belong in the credential vault, never here."""
from pathlib import Path
from typing import Literal
import json
import os
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ModelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["openai", "claude", "gemini"]
    model: str = Field(min_length=1)
    mode: Literal["custom", "native"] = "custom"
    capabilities: set[str] = Field(default_factory=lambda: {"text", "vision", "tools"})
    enabled: bool = True
    priority: int = 0
    latency_ms: int = Field(default=1000, ge=0)
    input_per_million: float = Field(default=0, ge=0, allow_inf_nan=False)
    output_per_million: float = Field(default=0, ge=0, allow_inf_nan=False)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profiles: dict[str, ModelProfile] = Field(default_factory=dict)
    routing: Literal["single", "auto", "custom"] = "single"
    selected: str = ""
    roles: dict[str, str] = Field(default_factory=dict)
    authorized_providers: set[str] = Field(default_factory=set)
    allow_fallback: bool = False
    allowed_windows: list[str] = Field(default_factory=list)
    applications: dict[str, str] = Field(default_factory=dict)
    max_actions: int = Field(default=100, ge=1, le=10000)
    max_seconds: float = Field(default=900, gt=0, allow_inf_nan=False)
    max_tokens: int = Field(default=100000, ge=1)
    max_usd: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    reserve_per_request_usd: float = Field(default=0.25, gt=0, allow_inf_nan=False)
    timeout: float = Field(default=45, gt=0, le=300, allow_inf_nan=False)
    context_turns: int = Field(default=40, ge=2, le=200)
    stream: bool = True
    persist_history: bool = False
    save_screenshots: bool = False
    capture_all_monitors: bool = False
    screenshot_width: int = Field(default=1600, ge=320, le=4096)
    microphone_device: int | None = None
    audio_provider: Literal["openai", "windows"] = "openai"
    audio_language: str = ""
    speak_updates: bool = False
    vad: bool = False
    critique_rounds: int = Field(default=2, ge=0, le=5)

    @model_validator(mode="after")
    def references(self):
        for name in [self.selected, *self.roles.values()]:
            if name and name not in self.profiles:
                raise ValueError("Routing references an unknown model profile")
        if not self.authorized_providers <= {"openai", "claude", "gemini"}:
            raise ValueError("Unknown provider authorization")
        return self


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def load_settings(path=".app-data/settings.json"):
    path = Path(path)
    return Settings.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else Settings()


def save_settings(settings, path=".app-data/settings.json"):
    atomic_json(path, settings.model_dump(mode="json"))
