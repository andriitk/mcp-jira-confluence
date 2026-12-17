"""Input types for the Confluence tools, and the one place that understands page links."""

import base64
import binascii
import re
from typing import Annotated
from urllib.parse import parse_qs, urlparse

from pydantic import Field

PageRef = Annotated[
    str,
    Field(
        description="Page link as found in an issue or a page, or the numeric page id.", min_length=1, max_length=2000
    ),
]
Part = Annotated[int, Field(description="Which part of a long page to return.", ge=1)]
IncludePageComments = Annotated[bool, Field(description="Also return the page's comment threads (with part 1).")]
Cql = Annotated[str, Field(description="CQL query.", min_length=1, max_length=2000)]
MaxPages = Annotated[int, Field(description="Number of results to return.", ge=1, le=50)]

_PAGE_PATH = re.compile(r"^/wiki/spaces/[^/]+/pages/(?:edit-v2/|edit/)?(\d+)(?:/|$)")
_TINY_PATH = re.compile(r"^/wiki/x/([A-Za-z0-9_-]{1,11})/?$")


def _tiny_id(code: str) -> str | None:
    """/wiki/x/<code> holds the page id itself: little-endian bytes in base64, trailing zeros dropped."""
    padded = code.replace("-", "/").replace("_", "+").ljust(11, "A") + "="
    try:
        number = int.from_bytes(base64.b64decode(padded, validate=True), "little")
    except binascii.Error:
        return None
    return str(number) if 0 < number < 2**63 else None


def parse_page_id(ref: str, site_url: str) -> str:
    """The page id behind a link or a bare id. Raises ValueError with a message for the agent.

    A link to another site is refused: its id could belong to an unrelated page on this one.
    """
    ref = ref.strip()
    if ref.isascii() and ref.isdigit():
        return ref
    url = urlparse(ref)
    if url.scheme not in ("http", "https") or not url.hostname:
        raise ValueError(f"not a Confluence page link or id: {ref!r}")
    if url.hostname != urlparse(site_url).hostname:
        raise ValueError(f"this link is on {url.hostname}, but this server only reads {site_url}")
    if match := _PAGE_PATH.match(url.path):
        return match[1]
    query = parse_qs(url.query)
    for name in ("pageId", "homepageId"):
        value = query.get(name, [""])[0]
        if url.path.startswith("/wiki/") and value.isascii() and value.isdigit():
            return value
    if (match := _TINY_PATH.match(url.path)) and (page_id := _tiny_id(match[1])):
        return page_id
    raise ValueError(f"no page id in {ref!r}; only pages are supported, try search_pages with the title")
