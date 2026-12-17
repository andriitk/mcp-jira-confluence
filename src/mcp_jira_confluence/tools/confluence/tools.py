"""Confluence tools. Read the documents a task refers to, find others, comment on a page.

Registered only when CONFLUENCE_ENABLED is set. As with Jira, nothing can be edited or deleted.
"""

from fastmcp.dependencies import Depends
from fastmcp.exceptions import ToolError

from mcp_jira_confluence.misc.di import provide_confluence_client, provide_jira_client
from mcp_jira_confluence.tools import adf
from mcp_jira_confluence.tools.atlassian import AtlassianError
from mcp_jira_confluence.tools.jira.client import JiraClient
from mcp_jira_confluence.tools.jira.schemas import NonEmptyMarkdown

from . import render
from .client import ConfluenceClient
from .schemas import Cql, IncludePageComments, MaxPages, PageRef, Part, parse_page_id


def _page_id(ref: str, confluence: ConfluenceClient) -> str:
    try:
        return parse_page_id(ref, confluence.caller.site_url)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc


async def get_page(
    page: PageRef,
    part: Part = 1,
    include_comments: IncludePageComments = True,
    confluence: ConfluenceClient = Depends(provide_confluence_client),
    jira: JiraClient = Depends(provide_jira_client),
) -> str:
    """Read a Confluence page as Markdown: content, attachment names, comment threads.

    Use it for Confluence links found in an issue. A long page comes in parts; attachments and comments
    come with part 1. Macros that cannot be shown are marked in the text.
    """
    page_id = _page_id(page, confluence)
    try:
        doc = await confluence.get_page(page_id)
        parts = render.split_parts(render.body_markdown(doc))
        if part > len(parts):
            raise ToolError(f"The page has {len(parts)} part(s); part {part} does not exist.")
        attachments, threads, truncated = None, None, False
        if part == 1:
            attachments = await confluence.get_attachments(page_id)
            if include_comments:
                threads, truncated = await confluence.get_threads(page_id)
    except AtlassianError as exc:
        raise ToolError(str(exc)) from exc
    try:
        # Confluence returns account ids only; the Jira scopes already cover looking up their names.
        names = await jira.user_names(render.account_ids(doc, threads or []))
    except AtlassianError:
        names = {}
    return render.render_page(doc, part, parts, attachments, threads, truncated, names, confluence.caller.site_url)


async def search_pages(
    cql: Cql,
    max_results: MaxPages = 10,
    confluence: ConfluenceClient = Depends(provide_confluence_client),
) -> str:
    """Find Confluence pages with CQL. Each result has its title, id, space, link and a short excerpt.

    ## Examples
    - Full text: type = page AND text ~ "billing retry policy"
    - By title in a space: type = page AND space = ENG AND title ~ "architecture"
    - Recent: type = page AND lastmodified >= now("-14d") ORDER BY lastmodified DESC
    """
    try:
        results = await confluence.search(cql, max_results)
    except AtlassianError as exc:
        raise ToolError(str(exc)) from exc
    return render.render_search(results, confluence.caller.site_url)


async def add_page_comment(
    page: PageRef,
    body: NonEmptyMarkdown,
    confluence: ConfluenceClient = Depends(provide_confluence_client),
) -> str:
    """Post a comment under a Confluence page, visible to everyone who can see the page. It cannot be
    edited or deleted through this server, so post the final text once, and only when the user asked for it.

    Takes the same Markdown as add_comment.

    ## Returns
    The comment id and a link to it.
    """
    if not body.strip():
        raise ToolError("Comment body is empty.")
    page_id = _page_id(page, confluence)
    try:
        comment = await confluence.add_comment(page_id, adf.from_markdown(body))
    except AtlassianError as exc:
        raise ToolError(str(exc)) from exc
    site = confluence.caller.site_url
    link = render.web_url(comment, site) or f"{site}/wiki/pages/viewpage.action?pageId={page_id}"
    return f"Comment {comment['id']} added: {link}"
