"""Discover account-eligible models and transcribe through the public Responses API."""

from __future__ import annotations

import asyncio
import base64
import json
import re
from collections.abc import AsyncIterator

import httpx

from marginalia.chatgpt_accounts import RESOURCE, Account, ChatGPTError, PlanRequest, accounts
from marginalia.config import CHATGPT_PROVIDER_ID, CHATGPT_PROVIDER_NAME
from marginalia.ocr.engine import EngineInfo
from marginalia.ocr.prompts import SYSTEM_PROMPT

_TIMEOUT = httpx.Timeout(connect=5.0, read=120.0, write=30.0, pool=10.0)
_ERRORS = {
    "subscription_sharing_user_not_eligible": (
        "chatgpt_ineligible",
        "This ChatGPT account or workspace is ineligible for direct plan use.",
    ),
    "subscription_sharing_usage_limit_exceeded": (
        "chatgpt_usage_limit",
        "The ChatGPT plan usage limit was reached. Check ChatGPT usage settings before retrying.",
    ),
    "subscription_sharing_usage_unavailable": (
        "chatgpt_unavailable",
        "ChatGPT could not check available plan usage. Wait briefly, then retry OCR.",
    ),
    "subscription_sharing_user_unavailable": (
        "chatgpt_unavailable",
        "ChatGPT could not check this account or workspace. Wait briefly, then retry OCR.",
    ),
    "subscription_sharing_unsupported_capability": (
        "chatgpt_unsupported",
        "The selected ChatGPT model or plan does not support this OCR request.",
    ),
    "subscription_sharing_route_not_supported": (
        "chatgpt_unsupported",
        "OpenAI rejected the Responses API route for this ChatGPT connection.",
    ),
    "subscription_sharing_invalid_user": (
        "needs_chatgpt_sign_in",
        "OpenAI could not validate the ChatGPT account. Sign in to the saved account again.",
    ),
    "chatpass_v2_scope_not_authorized": (
        "needs_chatgpt_permission",
        "OpenAI rejected the permission for ChatGPT plan use. Check the account and its allowed apps.",
    ),
    "chatpass_v2_invalid_authorization_context": (
        "needs_chatgpt_permission",
        "OpenAI rejected the authorization for ChatGPT plan use. Check the account and its allowed apps.",
    ),
}
_HTTP_ERRORS = {
    401: _ERRORS["subscription_sharing_invalid_user"],
    403: ("chatgpt_ineligible", "OpenAI denied ChatGPT plan access for this account, workspace, or region."),
    429: _ERRORS["subscription_sharing_usage_limit_exceeded"],
    503: ("chatgpt_unavailable", "ChatGPT plan routing is temporarily unavailable. Wait briefly, then retry OCR."),
}


def _provider_error(error: object, status: int = 502, request_id: str | None = None) -> ChatGPTError:
    code = error.get("code") if isinstance(error, dict) else None
    known_error = _ERRORS.get(code) if isinstance(code, str) else None
    state, message = known_error or _HTTP_ERRORS.get(
        status, ("chatgpt_failed", "ChatGPT did not complete the request. Check the account and retry OCR.")
    )
    if request_id and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", request_id):
        message = f"{message} OpenAI request {request_id}."
    return ChatGPTError(state, message, status if 400 <= status < 600 else 502)


def _response_error(response: httpx.Response) -> ChatGPTError:
    try:
        payload = response.json()
    except ValueError:
        payload = None
    error = payload.get("error") if isinstance(payload, dict) else None
    return _provider_error(error, response.status_code, response.headers.get("x-request-id"))


def _headers(account: Account) -> dict[str, str]:
    if account.tokens is None or account.tokens.access is None:
        raise ChatGPTError("needs_chatgpt_sign_in", "Sign in to the saved ChatGPT account.")
    return {"Authorization": f"Bearer {account.tokens.access}"}


def list_chatgpt_models(account_id: str) -> dict[str, str]:
    """Return slug-to-display-name pairs in OpenAI's order for the selected account."""
    request = PlanRequest()
    try:
        with accounts.plan_request(account_id, request):
            headers = _headers(accounts.session(account_id))
            request.check_active()
            response = httpx.get(f"{RESOURCE}/models", headers=headers, timeout=10)
            request.check_active()
        if not response.is_success:
            raise _response_error(response)
        payload = response.json()
        models = payload.get("models") if isinstance(payload, dict) else None
        if isinstance(models, list):
            return {
                entry["slug"]: entry["display_name"]
                for entry in models
                if isinstance(entry, dict)
                and entry.get("visibility") == "list"
                and isinstance(entry.get("slug"), str)
                and entry["slug"].strip()
                and len(entry["slug"]) <= 512
                and entry["slug"].isprintable()
                and isinstance(entry.get("display_name"), str)
                and entry["display_name"].strip()
                and entry["display_name"].isprintable()
            }
    except (httpx.HTTPError, ValueError):
        pass
    raise ChatGPTError("chatgpt_unavailable", "Could not list models for this ChatGPT account. Try again shortly.", 503)


class ChatGPTEngine:
    """Keep the saved job account and slug on every model lookup and page request."""

    def __init__(self, account_id: str, model: str) -> None:
        self.info = EngineInfo(
            id=CHATGPT_PROVIDER_ID, display_name=CHATGPT_PROVIDER_NAME, kind="cloud", current_model=model
        )
        self._account_id = account_id
        self._model = model

    def models(self) -> list[str]:
        """List eligible model slugs for the saved account."""
        return list(list_chatgpt_models(self._account_id))

    async def transcribe_page(self, image_png: bytes, prompt: str) -> AsyncIterator[str]:
        """Stream page text until the Responses API explicitly reports completion."""
        image = f"data:image/png;base64,{base64.b64encode(image_png).decode('ascii')}"
        payload = {
            "model": self._model,
            "instructions": SYSTEM_PROMPT,
            "input": [
                {
                    "role": "user",
                    "content": [{"type": "input_text", "text": prompt}, {"type": "input_image", "image_url": image}],
                }
            ],
            "store": False,
            "stream": True,
        }
        loop = asyncio.get_running_loop()
        chunks: asyncio.Queue[str | None] = asyncio.Queue()

        def cancel_reader() -> None:
            if not reader.done() and not reader.cancelling():
                reader.cancel()

        def schedule_cancel() -> None:
            loop.call_soon_threadsafe(cancel_reader)

        request = PlanRequest(cancel=schedule_cancel)
        # The reader owns HTTPX so sign-out can close it even when a caller is paused at a delta.
        reader = asyncio.create_task(self._read_page(payload, request, chunks))
        reader.add_done_callback(lambda _: chunks.put_nowait(None))
        try:
            while (text := await chunks.get()) is not None:
                request.check_active()
                chunks.task_done()
                yield text
            request.check_active()
            await reader
        finally:
            cancel_reader()
            await asyncio.shield(asyncio.gather(reader, return_exceptions=True))

    async def _read_page(self, payload: dict, request: PlanRequest, chunks: asyncio.Queue[str | None]) -> None:
        try:
            with accounts.plan_request(self._account_id, request):
                session = await asyncio.to_thread(accounts.session, self._account_id)
                headers = _headers(session)
                request.check_active()
                async with (
                    httpx.AsyncClient(timeout=_TIMEOUT) as client,
                    client.stream("POST", f"{RESOURCE}/responses", json=payload, headers=headers) as response,
                ):
                    if not response.is_success:
                        await response.aread()
                        raise _response_error(response)
                    async for text in _stream_text(response):
                        await chunks.put(text)
                        # Keep the request registered until the consumer accepts each delta.
                        await chunks.join()
                current = await asyncio.to_thread(accounts.get, self._account_id)
                if not current.plan_enabled or current.revision != session.revision:
                    raise ChatGPTError(
                        "session_changed", "The saved ChatGPT session changed. Review it before retrying OCR."
                    )
        except httpx.HTTPError:
            raise ChatGPTError(
                "chatgpt_unavailable", "The ChatGPT connection ended before OCR completed. Try again shortly.", 503
            ) from None


async def _stream_text(response: httpx.Response) -> AsyncIterator[str]:
    request_id = response.headers.get("x-request-id")
    async for event, payload in _events(response.aiter_lines()):
        kind = payload.get("type") or event
        if not isinstance(kind, str):
            raise _provider_error(None, request_id=request_id)
        if event == "error" or kind == "error":
            raise _provider_error(payload.get("error", payload), request_id=request_id)
        if event and event != kind:
            raise _provider_error(None, request_id=request_id)
        if kind in {"response.failed", "response.incomplete"}:
            result = payload.get("response")
            error = result.get("error") if isinstance(result, dict) else payload.get("error")
            raise _provider_error(error, request_id=request_id)
        if kind in {"response.refusal.delta", "response.refusal.done"}:
            raise ChatGPTError("chatgpt_refused", "ChatGPT declined to transcribe this page.")
        if kind == "response.output_text.delta":
            delta = payload.get("delta")
            if not isinstance(delta, str):
                raise _provider_error(None, request_id=request_id)
            if delta:
                yield delta
        if kind == "response.completed":
            result = payload.get("response")
            if isinstance(result, dict) and (
                result.get("status", "completed") != "completed" or _contains_refusal(result)
            ):
                raise ChatGPTError("chatgpt_refused", "ChatGPT did not complete a transcription for this page.")
            return
    raise _provider_error(None, request_id=request_id)


def _contains_refusal(result: dict) -> bool:
    output = result.get("output")
    if not isinstance(output, list):
        return False
    for item in output:
        content = item.get("content") if isinstance(item, dict) else None
        if isinstance(content, list) and any(
            isinstance(part, dict) and part.get("type") == "refusal" for part in content
        ):
            return True
    return False


async def _events(lines: AsyncIterator[str]) -> AsyncIterator[tuple[str, dict]]:
    event = ""
    data: list[str] = []
    async for line in lines:
        if line:
            field, _, value = line.partition(":")
            if field == "event":
                event = value.removeprefix(" ")
            elif field == "data":
                data.append(value.removeprefix(" "))
            continue
        if data and data != ["[DONE]"]:
            try:
                payload = json.loads("\n".join(data))
            except json.JSONDecodeError:
                raise _provider_error(None) from None
            if not isinstance(payload, dict):
                raise _provider_error(None)
            yield event, payload
        elif event == "error":
            raise _provider_error(None)
        event = ""
        data.clear()
