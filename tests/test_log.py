"""What reaches the log, through the same stdlib logger uvicorn writes to."""

import logging

import pytest

from mcp_jira_confluence.misc.log import setup_logging


@pytest.mark.parametrize("environment", ["local", "production"])
def test_access_log_hides_query_strings(capsys, environment):
    """OAuth puts one-time codes and state into the callback URL."""
    setup_logging(environment=environment)
    args = ("127.0.0.1:5000", "GET", "/auth/callback?state=s3cret-state&code=s3cret-code", "1.1", 302)
    logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', *args)
    captured = capsys.readouterr()
    out = captured.out + captured.err
    assert "s3cret" not in out
    assert "GET /auth/callback?<hidden> HTTP/1.1" in out
    assert "302" in out
