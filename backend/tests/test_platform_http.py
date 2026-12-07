"""The shared HTTP helper for platform APIs: what it sends again by itself, and what it never does."""

from __future__ import annotations

import httpx
import pytest

from clipforge.platforms import http as platform_http
from clipforge.platforms.http import UNKNOWN_OUTCOME, PlatformError, request


@pytest.fixture
def answers(monkeypatch):
    """Answer the helper's requests from a script: each item is a status code or an exception class."""
    script: list = []
    sent: list[str] = []
    real_client = httpx.Client

    def handle(req: httpx.Request) -> httpx.Response:
        sent.append(req.method)
        step = script.pop(0)
        if isinstance(step, type) and issubclass(step, Exception):
            raise step("scripted failure", request=req)
        return httpx.Response(step, json={"id": "made"})

    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setattr(platform_http.time, "sleep", lambda _s: None)
    return script, sent


@pytest.mark.parametrize("failure", [503, 502, httpx.ReadTimeout, httpx.RemoteProtocolError])
def test_a_post_whose_answer_is_lost_is_not_sent_again(answers, failure):
    """It may have gone through: say so, and leave the decision to code that can look first."""
    script, sent = answers
    script.extend([failure, 201])
    with pytest.raises(PlatformError) as caught:
        request("pinterest", "POST", "https://api.example.com/v5/pins", idempotent=False)
    assert sent == ["POST"]
    assert caught.value.reason == UNKNOWN_OUTCOME and caught.value.retryable
    assert "may have gone through" in str(caught.value)


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ConnectTimeout, 429])
def test_a_post_that_certainly_did_nothing_is_sent_again(answers, failure):
    script, sent = answers
    script.extend([failure, 201])
    response = request("pinterest", "POST", "https://api.example.com/v5/pins", idempotent=False)
    assert response.status_code == 201 and sent == ["POST", "POST"]


def test_other_requests_are_still_retried(answers):
    script, sent = answers
    script.extend([503, httpx.ReadTimeout, 200])
    assert request("pinterest", "GET", "https://api.example.com/v5/boards").status_code == 200
    assert sent == ["GET", "GET", "GET"]
