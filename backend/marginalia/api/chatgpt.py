"""Loopback-only endpoints for managing ChatGPT plan connections."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from marginalia.api.schemas import ChatGPTSignInBody, ChatGPTSignInStart, ChatGPTSignInStatus, ChatGPTSignOut
from marginalia.chatgpt_accounts import ChatGPTError, accounts
from marginalia.chatgpt_oauth import sign_in

_LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", re.IGNORECASE)


def is_chatgpt_local(request: Request) -> bool:
    """Accept the installed app and its local Vite development frontend."""
    host = request.headers.get("host", "")
    if not _LOCAL_HOST.fullmatch(host) or request.headers.get("sec-fetch-site") == "cross-site":
        return False
    origin = request.headers.get("origin")
    if not origin:
        return True
    try:
        parsed = urlsplit(origin)
        return parsed.scheme in {"http", "https"} and _LOCAL_HOST.fullmatch(parsed.netloc) is not None
    except ValueError:
        return False


def require_chatgpt_local(request: Request) -> None:
    """Reject requests from non-loopback app origins."""
    if not is_chatgpt_local(request):
        raise HTTPException(403, "Open Marginalia on localhost to use a ChatGPT plan.")


router = APIRouter(prefix="/providers/chatgpt", dependencies=[Depends(require_chatgpt_local)])


@router.post("/sign-in")
def start_sign_in(body: ChatGPTSignInBody, response: Response) -> ChatGPTSignInStart:
    """Open a temporary callback listener and prepare the authorization URL."""
    try:
        attempt_id, url = sign_in.start(body.account_id, reconsent=body.reconsent)
    except ChatGPTError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    response.headers["Cache-Control"] = "no-store"
    return ChatGPTSignInStart(attempt_id=attempt_id, authorization_url=url)


def _result(attempt_id: str, response: Response, *, cancel: bool) -> ChatGPTSignInStatus:
    try:
        status, message, account_id = sign_in.status(attempt_id, cancel=cancel)
    except ChatGPTError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    response.headers["Cache-Control"] = "no-store"
    return ChatGPTSignInStatus(status=status, message=message, account_id=account_id)


@router.get("/sign-in/{attempt_id}")
def sign_in_status(attempt_id: str, response: Response) -> ChatGPTSignInStatus:
    """Get the sanitized state of an attempt."""
    return _result(attempt_id, response, cancel=False)


@router.delete("/sign-in/{attempt_id}")
def cancel_sign_in(attempt_id: str, response: Response) -> ChatGPTSignInStatus:
    """Cancel the attempt so its callback cannot save credentials."""
    return _result(attempt_id, response, cancel=True)


@router.delete("/accounts/{account_id}/session")
def sign_out(account_id: str) -> ChatGPTSignOut:
    """Disconnect a single saved account."""
    try:
        return ChatGPTSignOut(revocation_confirmed=accounts.sign_out(account_id))
    except ChatGPTError as exc:
        raise HTTPException(exc.status, str(exc)) from None


@router.post("/plan-notice", status_code=204)
def acknowledge_plan_notice() -> None:
    """Record that the user saw the one-time explanation of plan use."""
    try:
        accounts.acknowledge_plan_notice()
    except ChatGPTError as exc:
        raise HTTPException(exc.status, str(exc)) from None
