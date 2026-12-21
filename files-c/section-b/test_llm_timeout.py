"""The model call is bounded: one request of at most LLM_CALL_TIMEOUT seconds, no SDK retries.
Uses a local socket that accepts and never answers; no Token Factory, no key."""
import socket
import threading
import time

import openai
import pytest

import generator as g


@pytest.fixture
def silent_server():
    """Accepts connections, reads, never replies. Yields (base_url, connection counter)."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    conns, stop = [], threading.Event()

    def serve():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                c, _ = srv.accept()
            except OSError:
                continue
            conns.append(c)
    th = threading.Thread(target=serve, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.getsockname()[1]}/v1", conns
    stop.set()
    th.join()
    for c in conns:
        c.close()
    srv.close()


@pytest.fixture
def fake_provider(monkeypatch, silent_server):
    """conftest.py blocks openai.OpenAI in every test. Here the real class is allowed back, but only
    for a base URL on 127.0.0.1 (the silent server above), so nothing can reach the network."""
    base, conns = silent_server
    from openai._client import OpenAI as real  # the class conftest.py replaced on the package

    def local_only(*args, **kwargs):
        assert str(kwargs.get("base_url", "")).startswith("http://127.0.0.1:"), kwargs.get("base_url")
        return real(*args, **kwargs)
    monkeypatch.setattr(openai, "OpenAI", local_only)
    monkeypatch.setenv("TOKEN_FACTORY_API_KEY", "fake-key-not-used")
    monkeypatch.setenv("TOKEN_FACTORY_BASE_URL", base)
    g._client.cache_clear()
    yield conns
    g._client.cache_clear()


def test_client_does_not_retry(fake_provider):
    assert g._client().max_retries == 0 == g.LLM_MAX_RETRIES


def test_a_stalled_call_fails_after_one_timeout_with_one_request(monkeypatch, fake_provider):
    monkeypatch.setattr(g, "LLM_CALL_TIMEOUT", 1)
    start = time.monotonic()
    with pytest.raises(openai.APITimeoutError):
        g.token_factory_llm("fake-model", [{"role": "user", "content": "x"}], 0.2)
    elapsed = time.monotonic() - start
    assert 0.9 <= elapsed < 3, elapsed
    assert len(fake_provider) == 1, "the SDK must not retry: each retry would add a full timeout"


def test_the_call_timeout_leaves_room_in_an_attempt():
    """Worst case of one attempt's model calls (first + repair) stays under one verify run."""
    from verifier import CANDIDATE_TIMEOUT
    worst = g.LLM_CALL_TIMEOUT * (g.LLM_MAX_RETRIES + 1) * g.LLM_CALLS_PER_ATTEMPT
    assert g.LLM_CALL_TIMEOUT < CANDIDATE_TIMEOUT and worst <= CANDIDATE_TIMEOUT
