"""Render Confluence API payloads as compact Markdown for an agent."""

from __future__ import annotations

import html
import json
import re

from mcp_jira_confluence.tools import adf

from .client import Listing, Thread

PART_CHARS = 40_000
_HIGHLIGHT = re.compile(r"@@@(?:end)?hl@@@")


def _when(value: str | None) -> str:
    return value[:16].replace("T", " ") if value else ""


def body_markdown(item: dict) -> str:
    value = ((item.get("body") or {}).get("atlas_doc_format") or {}).get("value")
    return adf.to_markdown(json.loads(value)) if value else ""


def web_url(item: dict, site_url: str) -> str | None:
    path = (item.get("_links") or {}).get("webui")
    return f"{site_url}/wiki{path}" if path else None


def split_parts(text: str, size: int = PART_CHARS) -> list[str]:
    """Cut at a paragraph or line break when there is one in the second half of the part."""
    parts = []
    while len(text) > size:
        cut = text.rfind("\n\n", size // 2, size)
        if cut < 0:
            cut = text.rfind("\n", size // 2, size)
        if cut < 0:
            cut = size
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return [*parts, text]


def account_ids(page: dict, threads: list[Thread]) -> set[str]:
    comments = [c for t in threads for c in (t.root, *t.replies)]
    ids = {page.get("authorId"), *((x.get("version") or {}).get("authorId") for x in (page, *comments))}
    return {i for i in ids if i}


def render_page(
    page: dict,
    part: int,
    parts: list[str],
    attachments: Listing | None,
    threads: list[Thread] | None,
    threads_truncated: bool,
    names: dict[str, str],
    site_url: str,
) -> str:
    version = page.get("version") or {}

    def who(account_id: str | None) -> str:
        return names.get(account_id or "", account_id or "unknown")

    out = [f"# {page.get('title', '')}", f"URL: {web_url(page, site_url) or site_url}", ""]
    out += [
        f"- **Page id:** {page['id']}",
        f"- **Created:** {_when(page.get('createdAt'))} by {who(page.get('authorId'))}",
        f"- **Updated:** {_when(version.get('createdAt'))} by {who(version.get('authorId'))}"
        f" (version {version.get('number', '?')})",
    ]
    if page.get("status") not in (None, "current"):
        out.append(f"- **Status:** {page['status']}")
    if len(parts) > 1:
        out.append(f"- **Part:** {part} of {len(parts)}")
    out += ["", "## Content", "", parts[part - 1] or "_Empty page._"]
    if part < len(parts):
        out += ["", f"_The page continues: call `get_page` with part={part + 1}._"]

    if attachments and attachments.items:
        more = "+" if attachments.truncated else ""
        out += ["", f"## Attachments ({len(attachments.items)}{more})", ""]
        out += [f"- {a.get('title')} · {a.get('mediaType')}" for a in attachments.items]
        out.append("\nTheir contents cannot be opened through this server; open the page for images.")

    if threads is not None:
        out += ["", f"## Comment threads ({len(threads)})"]
        for thread in threads:
            for comment in (thread.root, *thread.replies):
                v = comment.get("version") or {}
                label = "reply" if comment is not thread.root else thread.kind
                if comment is thread.root and thread.kind == "inline":
                    label += f", {comment.get('resolutionStatus') or 'open'}"
                out += ["", f"### {who(v.get('authorId'))} · {_when(v.get('createdAt'))} · {label}", ""]
                quoted = (comment.get("properties") or {}).get("inlineOriginalSelection")
                if comment is thread.root and quoted:
                    out += [f"On the text: “{quoted}”", ""]
                out.append(body_markdown(comment))
        if threads_truncated:
            out += ["", "_There are more comments than shown; open the page to see all of them._"]
    return "\n".join(out).strip() + "\n"


def render_search(results: list[dict], site_url: str) -> str:
    def clean(text: str | None) -> str:
        return " ".join(html.unescape(_HIGHLIGHT.sub("", text or "")).split())

    if not results:
        return "No pages match."
    lines = []
    for r in results:
        content = r.get("content") or {}
        space = (r.get("resultGlobalContainer") or {}).get("title")
        facts = [f"{content.get('type', 'item')} `{content.get('id', '?')}`", space, _when(r.get("lastModified"))]
        lines.append(f"- {clean(r.get('title'))} · " + " · ".join(f for f in facts if f))
        if r.get("url"):
            lines.append(f"  {site_url}/wiki{r['url']}")
        if excerpt := clean(r.get("excerpt")):
            lines.append(f"  {excerpt[:300]}")
    return f"{len(results)} result(s) on {site_url}:\n" + "\n".join(lines)
