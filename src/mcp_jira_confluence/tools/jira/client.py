"""Thin async client for the Jira Cloud REST API v3, bound to one user's token and one site."""

from __future__ import annotations

from mcp_jira_confluence.tools.atlassian import AtlassianClient, AtlassianError

API_GATEWAY = "https://api.atlassian.com/ex/jira"
ISSUE_LIST_FIELDS = "summary,status,issuetype,priority,assignee,updated"
MAX_COMMENTS = 500
USERS_PER_REQUEST = 100


class JiraClient(AtlassianClient):
    product = "Jira"
    gateway = API_GATEWAY

    # -- reads --------------------------------------------------------------------------------------
    async def myself(self) -> dict:
        return await self.request("GET", "/rest/api/3/myself")

    async def get_issue(self, key: str) -> dict:
        return await self.request("GET", f"/rest/api/3/issue/{key}", params={"fields": "*all", "expand": "names"})

    async def get_comments(self, key: str) -> list[dict]:
        comments: list[dict] = []
        while len(comments) < MAX_COMMENTS:
            page = await self.request(
                "GET",
                f"/rest/api/3/issue/{key}/comment",
                params={"startAt": len(comments), "maxResults": 100, "orderBy": "created"},
            )
            batch = page.get("comments", [])
            comments.extend(batch)
            if not batch or len(comments) >= page.get("total", 0):
                break
        return comments

    async def get_remote_links(self, key: str) -> list[dict]:
        """Web links and linked Confluence pages; Jira keeps them outside the issue's fields."""
        return await self.request("GET", f"/rest/api/3/issue/{key}/remotelink") or []

    async def user_names(self, account_ids: set[str]) -> dict[str, str]:
        ids, names = sorted(account_ids), {}
        for start in range(0, len(ids), USERS_PER_REQUEST):
            batch = ids[start : start + USERS_PER_REQUEST]
            page = await self.request(
                "GET", "/rest/api/3/user/bulk", params={"accountId": batch, "maxResults": USERS_PER_REQUEST}
            )
            names |= {u["accountId"]: u["displayName"] for u in page.get("values", []) if u.get("displayName")}
        return names

    async def search(self, jql: str, limit: int) -> list[dict]:
        page = await self.request(
            "GET", "/rest/api/3/search/jql", params={"jql": jql, "maxResults": limit, "fields": ISSUE_LIST_FIELDS}
        )
        return page.get("issues", [])

    async def attachment_meta(self, attachment_id: str) -> dict:
        return await self.request("GET", f"/rest/api/3/attachment/{attachment_id}")

    async def download_attachment(self, attachment_id: str, max_bytes: int) -> bytes:
        url = f"{self._base}/rest/api/3/attachment/content/{attachment_id}"
        async with self._http.stream(
            "GET", url, params={"redirect": "false"}, headers={**self._auth, "Accept": "*/*"}
        ) as resp:
            if resp.is_error:
                await resp.aread()
                raise self.error(resp)
            chunks, total = [], 0
            async for chunk in resp.aiter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise AtlassianError(f"Attachment is larger than {max_bytes // 1_000_000} MB; open it in Jira.")
                chunks.append(chunk)
        return b"".join(chunks)

    # -- writes (no update or delete, by design) ------------------------------------------------------
    async def add_comment(self, key: str, body_adf: dict) -> dict:
        return await self.request("POST", f"/rest/api/3/issue/{key}/comment", json={"body": body_adf})

    async def create_issue(self, fields: dict) -> dict:
        return await self.request("POST", "/rest/api/3/issue", json={"fields": fields})
