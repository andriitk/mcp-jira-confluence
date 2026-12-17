"""Thin async client for Confluence Cloud: REST API v2, and v1 for CQL search (v2 has none)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from mcp_jira_confluence.tools.atlassian import AtlassianClient

MAX_ATTACHMENTS = 250
MAX_THREADS = 100
MAX_REPLIES = 100
REPLY_CONCURRENCY = 5


@dataclass(frozen=True)
class Thread:
    """A root comment with its replies. `kind` is 'footer' (under the page) or 'inline' (on a text passage)."""

    kind: str
    root: dict
    replies: list[dict]


@dataclass(frozen=True)
class Listing:
    items: list[dict]
    truncated: bool


class ConfluenceClient(AtlassianClient):
    product = "Confluence"
    gateway = "https://api.atlassian.com/ex/confluence"

    async def _list(self, path: str, limit: int, params: dict | None = None) -> Listing:
        """Follow cursors up to `limit` items, and say so when there was more."""
        items: list[dict] = []
        query = {**(params or {}), "limit": min(limit, 100)}
        while True:
            page = await self.request("GET", path, params=query)
            items.extend(page.get("results", []))
            following = (page.get("_links") or {}).get("next")
            cursor = parse_qs(urlparse(following).query).get("cursor") if following else None
            if not cursor or len(items) >= limit:
                return Listing(items[:limit], truncated=bool(cursor) or len(items) > limit)
            query["cursor"] = cursor[0]

    # -- reads --------------------------------------------------------------------------------------
    async def get_page(self, page_id: str) -> dict:
        return await self.request("GET", f"/wiki/api/v2/pages/{page_id}", params={"body-format": "atlas_doc_format"})

    async def get_attachments(self, page_id: str) -> Listing:
        return await self._list(f"/wiki/api/v2/pages/{page_id}/attachments", MAX_ATTACHMENTS)

    async def get_threads(self, page_id: str) -> tuple[list[Thread], bool]:
        """Footer and inline threads, oldest first, and whether anything was cut off."""
        body = {"body-format": "atlas_doc_format"}
        footer, inline = await asyncio.gather(
            self._list(f"/wiki/api/v2/pages/{page_id}/footer-comments", MAX_THREADS, body),
            self._list(f"/wiki/api/v2/pages/{page_id}/inline-comments", MAX_THREADS, body),
        )
        gate = asyncio.Semaphore(REPLY_CONCURRENCY)

        async def thread(kind: str, root: dict) -> tuple[Thread, bool]:
            async with gate:
                replies = await self._list(f"/wiki/api/v2/{kind}-comments/{root['id']}/children", MAX_REPLIES, body)
            return Thread(kind, root, replies.items), replies.truncated

        loaded = await asyncio.gather(
            *(thread("footer", c) for c in footer.items), *(thread("inline", c) for c in inline.items)
        )
        threads = sorted((t for t, _ in loaded), key=lambda t: (t.root.get("version") or {}).get("createdAt") or "")
        return threads, footer.truncated or inline.truncated or any(cut for _, cut in loaded)

    async def search(self, cql: str, limit: int) -> list[dict]:
        page = await self.request("GET", "/wiki/rest/api/search", params={"cql": cql, "limit": limit})
        return page.get("results", [])

    # -- writes (no update or delete, by design) ------------------------------------------------------
    async def add_comment(self, page_id: str, body_adf: dict) -> dict:
        body = {"representation": "atlas_doc_format", "value": json.dumps(body_adf)}
        return await self.request("POST", "/wiki/api/v2/footer-comments", json={"pageId": page_id, "body": body})
