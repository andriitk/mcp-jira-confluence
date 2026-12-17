"""What the Jira and Confluence clients share: the caller, authenticated requests, readable errors."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, ClassVar

import httpx2

MAX_RETRY_AFTER_S = 10.0


class AtlassianError(Exception):
    pass


@dataclass(frozen=True)
class Caller:
    """Who is calling and where: built per request from the verified access token."""

    token: str
    cloud_id: str
    site_url: str
    account_id: str
    name: str | None = None
    email: str | None = None
    confluence: bool = False
    """The token also grants the Confluence scopes on this site."""


def _detail(resp: httpx2.Response) -> str:
    """Jira sends `errorMessages` and an `errors` object, Confluence an `errors` list or a `message`."""
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:500]
    if not isinstance(body, dict):
        return resp.text[:500]
    messages = [str(m) for m in body.get("errorMessages") or []]
    errors = body.get("errors") or {}
    if isinstance(errors, dict):
        messages += [f"{k}: {v}" for k, v in errors.items()]
    else:
        messages += [str(e.get("detail") or e.get("title") or e) if isinstance(e, dict) else str(e) for e in errors]
    if not messages and body.get("message"):
        messages = [str(body["message"])]
    return "; ".join(messages) or resp.text[:500]


def _retry_after(resp: httpx2.Response) -> float:
    """One bounded wait on 429; a longer limit surfaces as an error instead of a hung tool call."""
    try:
        return min(float(resp.headers.get("Retry-After", "2")), MAX_RETRY_AFTER_S)
    except ValueError:
        return 2.0


class AtlassianClient:
    """One product's REST API through the Atlassian gateway, bound to one user's token and one site."""

    product: ClassVar[str]
    gateway: ClassVar[str]

    def __init__(self, http: httpx2.AsyncClient, caller: Caller):
        self._http = http
        self.caller = caller
        self._base = f"{self.gateway}/{caller.cloud_id}"
        self._auth = {"Authorization": f"Bearer {caller.token}"}

    def error(self, resp: httpx2.Response) -> AtlassianError:
        hint = {
            401: " (session expired or lacks a permission; reconnect the MCP server to log in again)",
            403: f" (your {self.product} account lacks permission)",
            404: " (does not exist, or is not visible to your account)",
        }.get(resp.status_code, "")
        return AtlassianError(f"{self.product} API {resp.status_code}{hint}: {_detail(resp)}")

    async def request(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = {**self._auth, "Accept": "application/json"}
        resp = await self._http.request(method, f"{self._base}{path}", headers=headers, **kwargs)
        if resp.status_code == 429:
            await asyncio.sleep(_retry_after(resp))
            resp = await self._http.request(method, f"{self._base}{path}", headers=headers, **kwargs)
        if resp.is_error:
            raise self.error(resp)
        return resp.json() if resp.content else None
