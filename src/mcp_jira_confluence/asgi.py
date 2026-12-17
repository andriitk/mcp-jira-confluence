from mcp_jira_confluence.containers import bootstrap


def build_app():
    """ASGI factory: `uvicorn --factory mcp_jira_confluence.asgi:build_app` (or any ASGI host)."""
    container = bootstrap()
    return container.mcp_app()
