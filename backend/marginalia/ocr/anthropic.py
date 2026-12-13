"""Claude image transcription through the public Anthropic Messages API."""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator

import httpx

from marginalia.ocr.engine import EngineInfo, OCRStreamError
from marginalia.ocr.prompts import SYSTEM_PROMPT

_API_URL = "https://api.anthropic.com/v1"
_API_VERSION = "2026-10-21"
_OCR_TIMEOUT = httpx.Timeout(connect=5.0, read=120.0, write=30.0, pool=10.0)
DEFAULT_CLAUDE_MODEL = "claude-sonnet-4-6"


def _headers(api_key: str) -> dict[str, str]:
    return {"x-api-key": api_key, "anthropic-version": _API_VERSION}


def get_claude_model(api_key: str, model: str) -> str:
    """Check that the chosen model or alias is available to this Anthropic account."""
    if not model or not model[0].isascii() or not model[0].isalnum():
        raise ValueError("Invalid Anthropic model ID.")
    if not all(char.isascii() and (char.isalnum() or char in "-_.") for char in model):
        raise ValueError("Invalid Anthropic model ID.")
    response = httpx.get(f"{_API_URL}/models/{model}", headers=_headers(api_key), timeout=4.0)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("id"), str):
        raise ValueError("Invalid Anthropic model response.")
    return model


class AnthropicEngine:
    """OCR transport for Claude using the user's own Anthropic API key."""

    def __init__(self, *, model: str, display_name: str, api_key: str | None) -> None:
        self.info = EngineInfo(id="claude", display_name=display_name, kind="cloud", current_model=model)
        self._model = model
        self._api_key = api_key

    def models(self) -> list[str]:
        if not self._api_key:
            return []
        try:
            return [get_claude_model(self._api_key, self._model)]
        except (httpx.HTTPError, ValueError):
            return []

    async def transcribe_page(self, image_png: bytes, prompt: str) -> AsyncIterator[str]:
        if not self._api_key:
            raise OCRStreamError("Claude requires an Anthropic API key.")

        image = {"type": "base64", "media_type": "image/png", "data": base64.b64encode(image_png).decode("ascii")}
        payload = {
            "model": self._model,
            "system": SYSTEM_PROMPT,
            "max_tokens": 8192,
            "stream": True,
            "messages": [
                {"role": "user", "content": [{"type": "image", "source": image}, {"type": "text", "text": prompt}]},
            ],
        }
        try:
            async with (
                httpx.AsyncClient(timeout=_OCR_TIMEOUT) as client,
                client.stream(
                    "POST", f"{_API_URL}/messages", headers=_headers(self._api_key), json=payload
                ) as response,
            ):
                response.raise_for_status()
                async for text in _transcription(response.aiter_lines()):
                    yield text
        except httpx.RemoteProtocolError:
            raise OCRStreamError("Anthropic disconnected before completing the transcription.") from None


async def _transcription(lines: AsyncIterator[str]) -> AsyncIterator[str]:
    stop_reason: str | None = None
    async for event, payload in _events(lines):
        kind = payload.get("type")
        if event == "error" or kind == "error":
            raise OCRStreamError("Anthropic returned a transcription error.")
        if kind == "content_block_start":
            text = _text_block(payload.get("content_block"), "text")
            if text:
                yield text
        elif kind == "content_block_delta":
            text = _text_block(payload.get("delta"), "text_delta")
            if text:
                yield text
        elif kind == "message_delta":
            delta = payload.get("delta")
            if isinstance(delta, dict) and isinstance(delta.get("stop_reason"), str):
                stop_reason = delta["stop_reason"]
        elif kind == "message_stop":
            if stop_reason == "end_turn":
                return
            raise OCRStreamError("Anthropic stopped before completing the transcription.")

    raise OCRStreamError("Anthropic stream ended without a completion signal.")


def _text_block(block: object, kind: str) -> str | None:
    if isinstance(block, dict) and block.get("type") == kind:
        text = block.get("text")
        if isinstance(text, str):
            return text
    return None


async def _events(lines: AsyncIterator[str]) -> AsyncIterator[tuple[str, dict]]:
    event = ""
    data: list[str] = []
    async for line in lines:
        if not line:
            if event == "error":
                raise OCRStreamError("Anthropic returned a transcription error.")
            if data:
                try:
                    payload = json.loads("\n".join(data))
                except json.JSONDecodeError:
                    raise OCRStreamError("Anthropic returned invalid stream data.") from None
                if not isinstance(payload, dict):
                    raise OCRStreamError("Anthropic returned invalid stream data.")
                yield event, payload
            event = ""
            data.clear()
            continue
        field, _, value = line.partition(":")
        if field == "event":
            event = value.removeprefix(" ")
        elif field == "data":
            data.append(value.removeprefix(" "))
