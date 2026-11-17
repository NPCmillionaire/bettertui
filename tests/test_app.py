"""End-to-end TUI tests driving the app with Textual's pilot."""

import pytest

from bettertui.app import BetterTUI
from bettertui.detail import HostDetail

pytestmark = pytest.mark.asyncio


async def _wait_for_hosts(app, pilot):
    for _ in range(20):
        await pilot.pause(0.05)
        if app.query_one("#hosts").row_count:
            return
    raise AssertionError("hosts never populated")


async def test_client_run_and_clear(client, fake_bettercap):
    await client.run("net.probe on")
    assert "net.probe on" in fake_bettercap.posted
    assert fake_bettercap.state["events"]
    await client.clear_events()
    assert fake_bettercap.state["events"] == []
    await client.aclose()


async def test_hosts_and_ports_render(client):
    app = BetterTUI(client, poll=0.2)
    async with app.run_test() as pilot:
        await _wait_for_hosts(app, pilot)
        hosts = app.query_one("#hosts")
        assert hosts.row_count == 2
        assert app.query_one("#modules").row_count == 4
        # The laptop has two scanned ports in meta.
        laptop = app._hosts_by_ip["192.168.1.42"]
        assert laptop.ports == ["tcp/22", "tcp/443"]
    await client.aclose()


async def test_host_detail_port_scan(client, fake_bettercap):
    app = BetterTUI(client, poll=0.2)
    async with app.run_test() as pilot:
        await _wait_for_hosts(app, pilot)
        app.query_one("#hosts").move_cursor(row=1)  # laptop
        app._open_detail()
        await pilot.pause(0.1)
        assert isinstance(app.screen, HostDetail)
        await pilot.click("#port_scan")
        await pilot.pause(0.2)
        assert "syn.scan 192.168.1.42 1 10000" in fake_bettercap.posted
    await client.aclose()


async def test_detail_guard_no_double_open(client):
    app = BetterTUI(client, poll=0.2)
    async with app.run_test() as pilot:
        await _wait_for_hosts(app, pilot)
        app.query_one("#hosts").move_cursor(row=0)
        app._open_detail()
        app._open_detail()  # second call must be a no-op
        await pilot.pause(0.1)
        assert len(app.screen_stack) == 2  # base + one modal only
    await client.aclose()


async def test_clear_log_clears_server_buffer(client, fake_bettercap):
    app = BetterTUI(client, poll=0.2)
    async with app.run_test() as pilot:
        await _wait_for_hosts(app, pilot)
        await app.action_clear_log().wait()
        assert fake_bettercap.state["events"] == []
    await client.aclose()
