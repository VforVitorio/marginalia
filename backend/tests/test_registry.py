"""``build_engine`` picks the correct adapter per provider."""

import pytest

from marginalia.config import ProviderConfig
from marginalia.ocr.anthropic import AnthropicEngine
from marginalia.ocr.engine import has_ocr_model
from marginalia.ocr.openai_compat import OpenAICompatEngine
from marginalia.ocr.registry import build_engine


def test_openai_compat_for_local_provider() -> None:
    provider = ProviderConfig(
        id="ollama",
        display_name="Ollama",
        kind="local",
        base_url="http://localhost:11434/v1",
        default_model="qwen3-vl:4b",
    )
    engine = build_engine(provider)
    assert isinstance(engine, OpenAICompatEngine)
    assert engine.info.kind == "local"
    assert engine.info.current_model == "qwen3-vl:4b"


def test_anthropic_engine_for_claude_provider() -> None:
    provider = ProviderConfig(id="claude", display_name="Claude", kind="cloud", default_model="claude-sonnet-4-6")
    engine = build_engine(provider)
    assert isinstance(engine, AnthropicEngine)
    assert engine.info.kind == "cloud"


def test_local_provider_without_base_url_raises() -> None:
    provider = ProviderConfig(id="broken", display_name="Broken", kind="local", default_model="x")
    with pytest.raises(ValueError, match="base_url"):
        build_engine(provider)


def test_gemini_catalogue_resource_prefix_preserves_the_model_match() -> None:
    assert has_ocr_model("gemini", "gemini-vision", ["models/gemini-vision"])
    assert not has_ocr_model("gemini", "gemini-vision", ["models/gemini-other"])
    assert not has_ocr_model("custom", "vision", ["models/vision"])
