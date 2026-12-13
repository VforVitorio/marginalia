"""The ``OCREngine`` contract: the seam that makes OCR backends interchangeable.

An engine takes one image and a prompt and streams text. It knows nothing about jobs, SSE, the vault,
or FastAPI (see docs/ARCHITECTURE.md §2). Breaking that ignorance breaks the testability of the whole
system: the orchestrator (``jobs/service.py``) is the only place that knows about pages and persistence.

--- WHERE TO CHANGE IF X CHANGES ---
- New OCR backend: implement this Protocol and register it in ``ocr/registry.py``.
- Change the streaming shape: here and in whoever consumes ``transcribe_page`` (``jobs/service.py``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator

EngineKind = Literal["local", "cloud"]


class OCRSelection(BaseModel):
    """Public identifiers for an OCR provider, model, and optional account."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    provider_id: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=512)
    account_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,128}$")

    @field_validator("provider_id", "model")
    @classmethod
    def reject_control_characters(cls, identifier: str) -> str:
        if not identifier.isprintable():
            raise ValueError("Provider and model identifiers must be printable.")
        return identifier


def has_ocr_model(provider_id: str, selected: str, models: list[str]) -> bool:
    """Check a model selection against the identifiers returned by the provider."""
    if provider_id == "gemini":
        # Google's OpenAI-compatible catalogue may include the resource prefix.
        selected = selected.removeprefix("models/")
        return any(model.removeprefix("models/") == selected for model in models)
    return selected in models


class OCRStreamError(RuntimeError):
    """The provider failed to complete the transcription stream."""


@dataclass(frozen=True)
class EngineInfo:
    """Metadata for an OCR backend, used to display and select it in the UI."""

    id: str
    display_name: str
    kind: EngineKind
    current_model: str | None = None


@runtime_checkable
class OCREngine(Protocol):
    """Interchangeable OCR backend. Image -> streamed text, nothing else."""

    info: EngineInfo

    def models(self) -> list[str]:
        """Models available on this backend (empty list if they can't be queried)."""
        ...

    def transcribe_page(self, image_png: bytes, prompt: str) -> AsyncIterator[str]:
        """Stream the transcription of one page as text chunks."""
        ...
