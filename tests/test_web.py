"""Tests for the web dashboard server (bettertui.web)."""

from http.server import ThreadingHTTPServer

import httpx
import pytest

from bettertui.web import PAGE, _make_handler, _Proxy, _recipes_json


def test_recipes_json_shape():
    rows = _recipes_json()
    assert rows and all("id" in r and "steps" in r and "intrusive" in r for r in rows)
    # Params are serialised as dicts, not Param objects.
    dns = next(r for r in rows if r["id"] == "dns_spoof")
    assert dns["params"][0]["key"] == "domain"


def test_page_is_selfcontained_html():
    assert PAGE.lstrip().startswith("<!doctype html>")
    assert "/api/state" in PAGE and "/api/run" in PAGE


@pytest.fixture
def web_server(fake_bettercap):
    proxy = _Proxy(f"http://127.0.0.1:{fake_bettercap.port}", "user", "pass")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(proxy))
    import threading

    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        yield base, fake_bettercap
    finally:
        srv.shutdown()
        proxy.close()


def test_web_serves_page_and_state(web_server):
    base, _ = web_server
    with httpx.Client(base_url=base) as c:
        assert "<title>bettertui</title>" in c.get("/").text
        state = c.get("/api/state").json()
        assert state["ok"] is True
        assert len(state["session"]["lan"]["hosts"]) == 2
        assert c.get("/api/recipes").json()


def test_web_run_proxies_command(web_server):
    base, fake = web_server
    with httpx.Client(base_url=base) as c:
        r = c.post("/api/run", json={"cmd": "net.probe on"})
        assert r.json()["ok"] is True
        assert "net.probe on" in fake.posted
        # empty command is rejected without reaching bettercap
        assert c.post("/api/run", json={"cmd": ""}).status_code == 400


def test_web_clear_events(web_server):
    base, fake = web_server
    with httpx.Client(base_url=base) as c:
        assert c.delete("/api/events").json()["ok"] is True
    assert fake.state["events"] == []
