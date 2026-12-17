"""Confluence tools through the MCP client, against a fake Confluence with documented response shapes."""

import base64
import json
from dataclasses import replace

import httpx2
import pytest

from tests.conftest import SITE, adf

PAGE_URL = f"{SITE}/wiki/spaces/ENG/pages/42/Retry+policy"


async def call(client, name: str, args: dict):
    return await client.call_tool(name, args, raise_on_error=False)


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if c.type == "text")


def ok(payload: dict):
    return lambda r: httpx2.Response(200, json=payload)


def body(text: str) -> dict:
    return {"atlas_doc_format": {"representation": "atlas_doc_format", "value": json.dumps(adf(text))}}


def comment(id_: str, author: str, text: str, **extra) -> dict:
    version = {"authorId": author, "createdAt": f"2026-11-0{id_[0]}T10:00:00.000Z", "number": 1}
    return {"id": id_, "version": version, "body": body(text), **extra}


def page(text: str = "Retry three times.") -> dict:
    return {
        "id": "42",
        "status": "current",
        "title": "Retry policy",
        "authorId": "acc-1",
        "createdAt": "2026-10-01T10:00:00.000Z",
        "version": {"number": 7, "authorId": "acc-2", "createdAt": "2026-11-01T10:00:00.000Z"},
        "body": body(text),
        "_links": {"webui": "/spaces/ENG/pages/42/Retry+policy"},
    }


@pytest.fixture
def wiki(jira_api):
    v2 = "/api/v2"
    inline = comment(
        "3", "acc-2", "Why three?", resolutionStatus="open", properties={"inlineOriginalSelection": "three times"}
    )
    jira_api.confluence("GET", f"{v2}/pages/42", ok(page()))
    jira_api.confluence(
        "GET", f"{v2}/pages/42/attachments", ok({"results": [{"title": "flow.png", "mediaType": "image/png"}]})
    )
    jira_api.confluence(
        "GET", f"{v2}/pages/42/footer-comments", ok({"results": [comment("1", "acc-1", "Looks good.")]})
    )
    jira_api.confluence("GET", f"{v2}/pages/42/inline-comments", ok({"results": [inline]}))
    jira_api.confluence("GET", f"{v2}/footer-comments/1/children", ok({"results": [comment("2", "acc-2", "Thanks.")]}))
    jira_api.confluence("GET", f"{v2}/inline-comments/3/children", ok({"results": []}))
    users = [{"accountId": "acc-1", "displayName": "Dana Dev"}, {"accountId": "acc-2", "displayName": "Quinn QA"}]
    jira_api.route("GET", "/user/bulk", ok({"values": users}))
    return jira_api


def tiny(page_id: int) -> str:
    code = base64.b64encode(page_id.to_bytes(8, "little")).decode().rstrip("=").rstrip("A")
    return code.replace("/", "-").replace("+", "_")


# ── get_page ─────────────────────────────────────────────────────────


async def test_page_comes_with_people_attachments_and_threads(mcp_client, wiki):
    result = await call(mcp_client, "get_page", {"page": PAGE_URL})
    out = text_of(result)
    assert not result.is_error, out
    assert out.startswith("# Retry policy\n")
    assert f"URL: {PAGE_URL}" in out
    assert "by Quinn QA (version 7)" in out
    assert "Retry three times." in out
    assert "- flow.png · image/png" in out
    assert "### Dana Dev · 2026-11-01 10:00 · footer\n\nLooks good." in out
    assert "### Quinn QA · 2026-11-02 10:00 · reply\n\nThanks." in out
    assert "inline, open\n\nOn the text: “three times”\n\nWhy three?" in out


@pytest.mark.parametrize(
    "ref",
    [
        "42",
        f"{SITE}/wiki/spaces/ENG/pages/42",
        f"{SITE}/wiki/spaces/~user/pages/edit-v2/42?draftShareId=1",
        f"{SITE}/wiki/pages/viewpage.action?pageId=42",
        f"{SITE}/wiki/spaces/ENG/overview?homepageId=42",
        f"{SITE}/wiki/x/{tiny(42)}",
    ],
)
async def test_every_link_form_reaches_the_page(mcp_client, wiki, ref):
    assert "# Retry policy" in text_of(await call(mcp_client, "get_page", {"page": ref}))


@pytest.mark.parametrize("page_id", [64, 1_234_567_890, 5_000_000_000_123])
async def test_short_links_decode_large_ids(mcp_client, jira_api, page_id):
    await call(mcp_client, "get_page", {"page": f"{SITE}/wiki/x/{tiny(page_id)}"})
    assert jira_api.requests[0].url.path.endswith(f"/pages/{page_id}")


@pytest.mark.parametrize(
    "ref,reason",
    [
        ("https://globex.atlassian.net/wiki/spaces/ENG/pages/42", "only reads"),  # same id, another organisation
        (f"{SITE}/wiki/spaces/ENG/blog/2026/11/01/42/News", "only pages are supported"),
        (f"{SITE}/l/cp/abcDEF12", "no page id"),
        ("retry policy", "not a Confluence page link"),
    ],
)
async def test_other_links_are_refused_without_a_request(mcp_client, jira_api, ref, reason):
    result = await call(mcp_client, "get_page", {"page": ref})
    assert result.is_error
    assert reason in text_of(result)
    assert jira_api.requests == []


async def test_long_page_is_read_in_parts_without_losing_text(mcp_client, wiki, monkeypatch):
    monkeypatch.setattr("mcp_jira_confluence.tools.confluence.render.split_parts.__defaults__", (100,))
    words = [f"word{i}" for i in range(40)]
    wiki.confluence("GET", "/api/v2/pages/42", ok(page("\n".join(words))))
    first = text_of(await call(mcp_client, "get_page", {"page": "42"}))
    assert "call `get_page` with part=2" in first
    total = int(first.split("**Part:** 1 of ")[1].split("\n")[0])
    seen = first
    for part in range(2, total + 1):
        seen += text_of(await call(mcp_client, "get_page", {"page": "42", "part": part}))
    assert all(f"{w}\n" in seen for w in words)
    beyond = await call(mcp_client, "get_page", {"page": "42", "part": total + 1})
    assert beyond.is_error


async def test_comments_follow_the_cursor(mcp_client, wiki):
    def footer(request):
        if request.url.params.get("cursor") == "abc":
            return httpx2.Response(200, json={"results": [comment("2", "acc-2", "Second page.")]})
        following = {"next": "/wiki/api/v2/pages/42/footer-comments?cursor=abc"}
        return httpx2.Response(200, json={"results": [comment("1", "acc-1", "First page.")], "_links": following})

    wiki.confluence("GET", "/api/v2/pages/42/footer-comments", footer)
    wiki.confluence("GET", "/api/v2/footer-comments/2/children", ok({"results": []}))
    out = text_of(await call(mcp_client, "get_page", {"page": "42"}))
    assert "First page." in out and "Second page." in out


async def test_page_without_comments_skips_those_calls(mcp_client, wiki):
    out = text_of(await call(mcp_client, "get_page", {"page": "42", "include_comments": False}))
    assert "Comment threads" not in out
    assert not any("comments" in str(r.url) for r in wiki.requests)


async def test_unknown_names_do_not_hide_the_page(mcp_client, wiki):
    wiki.route("GET", "/user/bulk", lambda r: httpx2.Response(403, json={"errorMessages": ["no"]}))
    out = text_of(await call(mcp_client, "get_page", {"page": "42"}))
    assert "Retry three times." in out and "by acc-2" in out


async def test_missing_page_is_a_clean_error(mcp_client, jira_api):
    error = {"errors": [{"status": 404, "code": "NOT_FOUND", "title": "Not Found", "detail": None}]}
    jira_api.confluence("GET", "/api/v2/pages/9", lambda r: httpx2.Response(404, json=error))
    result = await call(mcp_client, "get_page", {"page": "9"})
    assert result.is_error
    assert "Confluence API 404" in text_of(result) and "Not Found" in text_of(result)


# ── search_pages ─────────────────────────────────────────────────────


async def test_search_lists_pages_with_links(mcp_client, jira_api):
    hit = {
        "content": {"id": "42", "type": "page"},
        "title": "@@@hl@@@Retry@@@endhl@@@ policy",
        "excerpt": "Retry &amp; back off",
        "url": "/spaces/ENG/pages/42/Retry+policy",
        "resultGlobalContainer": {"title": "Engineering"},
        "lastModified": "2026-11-01T10:00:00.000Z",
    }
    jira_api.confluence("GET", "/rest/api/search", ok({"results": [hit]}))
    out = text_of(await call(mcp_client, "search_pages", {"cql": 'text ~ "retry"', "max_results": 5}))
    assert "- Retry policy · page `42` · Engineering · 2026-11-01 10:00" in out
    assert PAGE_URL in out and "Retry & back off" in out
    assert jira_api.requests[-1].url.params["cql"] == 'text ~ "retry"'
    assert jira_api.requests[-1].url.params["limit"] == "5"


# ── add_page_comment ─────────────────────────────────────────────────


async def test_comment_is_posted_under_the_page(mcp_client, jira_api):
    created = {"id": "777", "_links": {"webui": "/spaces/ENG/pages/42?focusedCommentId=777"}}
    jira_api.confluence("POST", "/api/v2/footer-comments", ok(created))
    result = await call(mcp_client, "add_page_comment", {"page": PAGE_URL, "body": "Done in **v2**"})
    assert text_of(result) == f"Comment 777 added: {SITE}/wiki/spaces/ENG/pages/42?focusedCommentId=777"
    sent = jira_api.last_json()
    assert sent["pageId"] == "42"
    assert sent["body"]["representation"] == "atlas_doc_format"
    assert json.loads(sent["body"]["value"])["content"][0]["content"][1]["marks"] == [{"type": "strong"}]


async def test_empty_comment_is_refused(mcp_client, jira_api):
    assert (await call(mcp_client, "add_page_comment", {"page": "42", "body": "  "})).is_error
    assert jira_api.requests == []


# ── sign-in without Confluence ───────────────────────────────────────


@pytest.mark.parametrize(
    "tool,args",
    [
        ("get_page", {"page": "42"}),
        ("search_pages", {"cql": "type = page"}),
        ("add_page_comment", {"page": "42", "body": "hi"}),
    ],
)
async def test_sign_in_without_confluence_says_what_to_do(mcp_client, stub_container, caller, jira_api, tool, args):
    stub_container.caller = lambda: replace(caller, confluence=False)
    result = await call(mcp_client, tool, args)
    assert result.is_error
    assert "does not cover Confluence" in text_of(result)
    assert jira_api.requests == []
