"""Record a GIF of a bettertui workflow — no real bettercap or recorder needed.

Spins up an in-process *fake* bettercap REST server that reacts to commands
(scan discovers a host, syn.scan finds ports, arp.spoof flips on and emits
events), drives the real TUI through a scripted workflow with Textual's pilot,
snapshots Textual's native SVG at each beat, rasterises with cairosvg, and
assembles the frames into an animated GIF with Pillow.

    python scripts/record_demo.py           # -> docs/bettertui-demo.gif

Pure Python: the only extra deps are cairosvg + Pillow (`pip install -e '.[dev]'`
plus those two). Nothing is sent to a real network.
"""

from __future__ import annotations

import asyncio
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cairosvg
from PIL import Image

from bettertui.api import BettercapClient
from bettertui.app import BetterTUI

OUT = Path(__file__).resolve().parent.parent / "docs" / "bettertui-demo.gif"
SIZE = (112, 32)  # terminal cols x rows


# --- an evolving fake bettercap -------------------------------------------
class FakeState:
    def __init__(self):
        self.modules = [
            {"name": "net.recon", "running": True},
            {"name": "net.probe", "running": False},
            {"name": "arp.spoof", "running": False},
            {"name": "net.sniff", "running": False},
            {"name": "dns.spoof", "running": False},
        ]
        self.hosts = [
            {"ipv4": "192.168.1.1", "mac": "a4:2b:8c:11:02:f0", "hostname": "router", "vendor": "Ubiquiti"},
            {"ipv4": "192.168.1.42", "mac": "de:ad:be:ef:00:01", "hostname": "laptop", "vendor": "Dell",
             "meta": {"values": {"tcp/22": "ssh", "tcp/443": ""}}},
        ]
        self.events = [
            {"time": "2026-11-17 12:04:33", "tag": "endpoint.new", "data": {"message": "192.168.1.42 detected (Dell)"}},
        ]

    def session(self):
        return {
            "version": "2.33.0",
            "interface": {"ipv4": "192.168.1.10"},
            "gateway": {"ipv4": "192.168.1.1"},
            "modules": self.modules,
            "lan": {"hosts": self.hosts},
        }

    def _mod(self, name, running):
        for m in self.modules:
            if m["name"] == name:
                m["running"] = running

    def _event(self, tag, msg):
        self.events.append({"time": "2026-11-17 12:05:00", "tag": tag, "data": {"message": msg}})

    def run(self, cmd: str):
        if cmd == "net.probe on":
            self._mod("net.probe", True)
            self.hosts.append({"ipv4": "192.168.1.77", "mac": "f0:18:98:21:aa:3c",
                               "hostname": "nas", "vendor": "Synology"})
            self._event("endpoint.new", "192.168.1.77 detected (Synology)")
        elif cmd == "net.probe off":
            self._mod("net.probe", False)
        elif cmd.startswith("syn.scan"):
            for h in self.hosts:
                if h["ipv4"] == "192.168.1.42":
                    h.setdefault("meta", {}).setdefault("values", {}).update(
                        {"tcp/22": "ssh", "tcp/80": "http", "tcp/443": "https", "tcp/3389": "rdp"})
            self._event("syn.scan", "192.168.1.42 open ports: 22, 80, 443, 3389")
        elif cmd == "arp.spoof on":
            self._mod("arp.spoof", True)
            self._event("arp.spoof", "arp spoofing 192.168.1.42 (full-duplex)")
        elif cmd in ("arp.spoof off",):
            self._mod("arp.spoof", False)
            self._event("arp.spoof", "arp spoofer stopped, restoring ARP cache")
        elif cmd == "net.sniff on":
            self._mod("net.sniff", True)
            self._event("net.sniff", "sniffer started")


def start_fake() -> tuple[ThreadingHTTPServer, int]:
    state = FakeState()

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
                self._send(state.session())
            elif self.path == "/api/events":
                self._send(state.events)
            else:
                self.send_response(404); self.end_headers()

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            cmd = json.loads(self.rfile.read(n) or b"{}").get("cmd", "")
            state.run(cmd)
            self._send({"success": True})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


# --- the scripted workflow -------------------------------------------------
async def record() -> list[tuple[str, int]]:
    """Return a list of (svg, hold_ms) frames captured along the workflow."""
    srv, port = start_fake()
    client = BettercapClient(port=port)
    app = BetterTUI(client, poll=0.4)
    frames: list[tuple[str, int]] = []

    def snap(title: str, hold_ms: int = 1400) -> None:
        frames.append((app.export_screenshot(title=title), hold_ms))

    async with app.run_test(size=SIZE) as pilot:
        await pilot.pause(0.6)
        snap("bettertui — connected", 1800)

        await pilot.press("s")                       # active scan
        await pilot.pause(0.6)
        snap("press 's' — active host scan finds the NAS", 1800)

        app.query_one("#hosts").move_cursor(row=1)   # select the laptop
        await pilot.pause(0.3)
        snap("select a host with ↑/↓", 1200)

        await pilot.press("enter")                   # host detail
        await pilot.pause(0.4)
        snap("Enter — per-host detail view", 2000)

        await pilot.press("escape")
        await pilot.pause(0.3)

        await pilot.press("a")                       # ARP spoof the selected host
        await pilot.pause(0.6)
        snap("press 'a' — ARP-spoof the selected host", 2200)

        await pilot.press("w")                       # recipe catalog
        await pilot.pause(0.4)
        snap("press 'w' — guided recipe catalog", 1800)

        await pilot.press("down")
        await pilot.press("down")
        await pilot.pause(0.3)
        snap("browse recipes — safe vs intrusive, with previews", 1800)

        await pilot.press("escape")
        await pilot.pause(0.3)

        await pilot.press("k")                       # stop spoofing
        await pilot.pause(0.6)
        snap("press 'k' — stop spoofing, restore ARP", 2200)

    await client.aclose()
    srv.shutdown()
    return frames


# --- rasterise + assemble --------------------------------------------------
def _fix_fonts(svg: str) -> str:
    """Point the SVG at a system monospace that has box-drawing + arrow glyphs.

    Textual embeds a Fira Code subset that lacks the box-drawing, arrow and
    bullet characters the UI uses, so cairosvg renders them as tofu. Menlo
    (shipped with macOS) covers them.
    """
    return svg.replace("Fira Code, monospace", "Menlo, monospace")


def svg_to_image(svg: str, scale: float = 1.0) -> Image.Image:
    png = cairosvg.svg2png(bytestring=_fix_fonts(svg).encode(), scale=scale)
    return Image.open(io.BytesIO(png)).convert("RGB")


def main() -> None:
    frames = asyncio.run(record())
    print(f"captured {len(frames)} frames; rasterising…")
    images, durations = [], []
    size = None
    for i, (svg, hold) in enumerate(frames):
        img = svg_to_image(svg)
        if size is None:
            size = img.size
        elif img.size != size:
            img = img.resize(size)
        images.append(img)
        durations.append(hold)
        print(f"  frame {i + 1}/{len(frames)}  {img.size[0]}x{img.size[1]}  {hold}ms")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(
        OUT,
        save_all=True,
        append_images=images[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )
    kb = OUT.stat().st_size / 1024
    print(f"wrote {OUT}  ({size[0]}x{size[1]}, {len(images)} frames, {kb:.0f} KB)")


if __name__ == "__main__":
    main()
