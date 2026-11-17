"""Shared fixture: a fake bettercap REST server in a background thread."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bettertui.api import BettercapClient


def _make_state():
    return {
        "session": {
            "version": "2.33",
            "interface": {"ipv4": "192.168.1.10"},
            "gateway": {"ipv4": "192.168.1.1"},
            "modules": [
                {"name": "net.probe", "running": False},
                {"name": "net.recon", "running": True},
                {"name": "arp.spoof", "running": False},
                {"name": "net.sniff", "running": False},
            ],
            "lan": {
                "hosts": [
                    {"ipv4": "192.168.1.1", "mac": "aa:bb:cc:dd:ee:ff", "hostname": "router", "vendor": "Cisco"},
                    {
                        "ipv4": "192.168.1.42",
                        "mac": "de:ad:be:ef:00:01",
                        "hostname": "laptop",
                        "vendor": "Dell",
                        "meta": {"values": {"tcp/22": "ssh", "tcp/443": ""}},
                    },
                ]
            },
        },
        "events": [
            {"time": "2026-10-03T12:04:33Z", "tag": "endpoint.new", "data": {"message": "192.168.1.42 detected"}}
        ],
        "posted": [],
    }


class FakeBettercap:
    def __init__(self):
        self.state = _make_state()
        self._srv = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.port = self._srv.server_address[1]
        self._thread = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._thread.start()

    @property
    def posted(self):
        return self.state["posted"]

    def stop(self):
        self._srv.shutdown()

    def _handler(fake):  # noqa: N805 - closure over the fake server
        state = fake.state

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/session":
                    self._send(state["session"])
                elif self.path == "/api/events":
                    self._send(state["events"])
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_DELETE(self):
                if self.path == "/api/events":
                    state["events"] = []
                self.send_response(200)
                self.end_headers()

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                cmd = json.loads(self.rfile.read(n) or b"{}").get("cmd", "")
                state["posted"].append(cmd)
                if cmd == "net.probe on":
                    state["session"]["modules"][0]["running"] = True
                self._send({"success": True})

        return H


@pytest.fixture
def fake_bettercap():
    fake = FakeBettercap()
    try:
        yield fake
    finally:
        fake.stop()


@pytest.fixture
def client(fake_bettercap):
    c = BettercapClient(port=fake_bettercap.port, username="user", password="pass")
    yield c
