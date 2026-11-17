"""Async client for the bettercap REST API (the `api.rest` module).

bettercap exposes a small HTTP API when the `api.rest` module is on:

    GET  /api/session            -> full session state (hosts, modules, env, ...)
    POST /api/session {"cmd":..} -> run a command, same as typing in the REPL
    GET  /api/events             -> recent events (newest last)
    DELETE /api/events           -> clear the event buffer
    WS   /api/events             -> live event stream (same path, upgraded)

Auth is HTTP Basic, using api.rest.username / api.rest.password.

This module keeps zero bettercap-specific logic beyond the transport and a
handful of light parsers. The TUI drives everything through `run()`.
"""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

# WebSocket streaming is optional: if the `websockets` package isn't installed
# the client falls back to polling /api/events. Importing lazily keeps it that
# way without a hard dependency.
try:  # pragma: no cover - trivial import guard
    import websockets  # type: ignore

    _HAVE_WS = True
except Exception:  # pragma: no cover
    websockets = None  # type: ignore
    _HAVE_WS = False


class BettercapError(Exception):
    """Raised when the API returns an error or cannot be reached."""


@dataclass
class Host:
    ip: str = ""
    mac: str = ""
    name: str = ""
    vendor: str = ""
    alive: bool = True
    first_seen: str = ""
    last_seen: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Host":
        return cls(
            ip=d.get("ipv4", "") or d.get("ip", ""),
            mac=d.get("mac", ""),
            name=d.get("hostname", "") or d.get("name", ""),
            vendor=d.get("vendor", ""),
            alive=d.get("alive", True),
            first_seen=d.get("first_seen", ""),
            last_seen=d.get("last_seen", ""),
            meta=_meta_values(d.get("meta")),
        )

    @property
    def ports(self) -> list[str]:
        """Open ports discovered by syn.scan, as sorted "proto/num" strings.

        bettercap stores scan results in the host's `meta` map under keys like
        "tcp/80" (value is the banner/service, often empty). We surface the keys
        that look like ports and leave everything else in `meta`.
        """
        out: list[str] = []
        for k in self.meta:
            key = str(k)
            if "/" in key and key.rsplit("/", 1)[-1].isdigit():
                out.append(key)
        return sorted(out, key=_port_key)


def _meta_values(meta: Any) -> dict[str, Any]:
    """Normalise a host's meta blob to a flat dict.

    bettercap has shipped meta as either a plain map or `{"values": {...}}`.
    """
    if isinstance(meta, dict):
        inner = meta.get("values")
        if isinstance(inner, dict):
            return dict(inner)
        return {k: v for k, v in meta.items() if k != "values"}
    return {}


def _port_key(p: str) -> tuple[str, int]:
    proto, _, num = p.rpartition("/")
    try:
        return (proto, int(num))
    except ValueError:
        return (proto, 0)


@dataclass
class Module:
    name: str = ""
    running: bool = False

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Module":
        return cls(name=d.get("name", ""), running=bool(d.get("running", False)))


# Event tags bettercap emits that are worth flagging in colour. Anything not
# listed renders neutral.
_ERROR_TAGS = ("error", "fail")
_WARN_TAGS = ("warning", "deauth", "arp.spoof", "dns.spoof", "lost")
_GOOD_TAGS = ("endpoint.new", "wifi.client.new", "wifi.ap.new", "handshake")


@dataclass
class Event:
    time: str = ""
    tag: str = ""
    message: str = ""

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Event":
        # bettercap event shapes vary by tag; pull a human string out of each.
        msg = d.get("message")
        if not msg:
            data = d.get("data")
            if isinstance(data, dict):
                msg = data.get("message") or data.get("Message") or ""
            elif isinstance(data, str):
                msg = data
            else:
                msg = ""
        return cls(time=d.get("time", ""), tag=d.get("tag", ""), message=str(msg))

    @property
    def severity(self) -> str:
        """One of "error", "warn", "good", "info" — drives log colouring."""
        tag = self.tag.lower()
        if any(t in tag for t in _ERROR_TAGS):
            return "error"
        if any(t in tag for t in _WARN_TAGS):
            return "warn"
        if any(t in tag for t in _GOOD_TAGS):
            return "good"
        return "info"


@dataclass
class Session:
    """A light snapshot of the pieces of /api/session the TUI renders."""

    hosts: list[Host] = field(default_factory=list)
    modules: list[Module] = field(default_factory=list)
    iface: str = ""
    gateway: str = ""
    version: str = ""

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Session":
        lan = d.get("lan") or {}
        hosts = [Host.from_json(h) for h in (lan.get("hosts") or [])]
        modules = [Module.from_json(m) for m in (d.get("modules") or [])]
        iface = (d.get("interface") or {}).get("ipv4", "")
        gateway = (d.get("gateway") or {}).get("ipv4", "")
        return cls(
            hosts=hosts,
            modules=modules,
            iface=iface,
            gateway=gateway,
            version=d.get("version", ""),
        )


class BettercapClient:
    """Thin async wrapper around the bettercap REST API."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8081,
        username: str = "user",
        password: str = "pass",
        scheme: str = "http",
        timeout: float = 5.0,
    ) -> None:
        self.host = host
        self.port = port
        self.scheme = scheme
        self._username = username
        self._password = password
        self.base = f"{scheme}://{host}:{port}"
        self._client = httpx.AsyncClient(
            base_url=self.base,
            auth=(username, password),
            timeout=timeout,
        )

    @property
    def can_stream(self) -> bool:
        return _HAVE_WS

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str) -> Any:
        try:
            resp = await self._client.get(path)
        except httpx.HTTPError as e:
            raise BettercapError(f"cannot reach bettercap at {self.base}: {e}") from e
        if resp.status_code == 401:
            raise BettercapError("401 unauthorized — check api.rest username/password")
        if resp.status_code >= 400:
            raise BettercapError(f"{path} -> HTTP {resp.status_code}")
        return resp.json()

    async def session(self) -> Session:
        return Session.from_json(await self._get("/api/session"))

    async def events(self) -> list[Event]:
        data = await self._get("/api/events")
        if not isinstance(data, list):
            return []
        return [Event.from_json(e) for e in data]

    async def clear_events(self) -> None:
        try:
            await self._client.delete("/api/events")
        except httpx.HTTPError:
            pass

    async def run(self, cmd: str) -> None:
        """Run a bettercap command (e.g. "net.probe on")."""
        try:
            resp = await self._client.post("/api/session", json={"cmd": cmd})
        except httpx.HTTPError as e:
            raise BettercapError(f"command failed: {e}") from e
        if resp.status_code == 401:
            raise BettercapError("401 unauthorized — check api.rest username/password")
        if resp.status_code >= 400:
            raise BettercapError(f'"{cmd}" -> HTTP {resp.status_code}: {resp.text[:200]}')

    async def stream_events(self) -> AsyncIterator[Event]:
        """Yield events live over the WebSocket endpoint.

        Raises BettercapError if streaming is unavailable (no `websockets`
        package) or the connection fails, so callers can fall back to polling.
        """
        if not _HAVE_WS:
            raise BettercapError("websockets package not installed — using polling")
        ws_scheme = "wss" if self.scheme == "https" else "ws"
        uri = f"{ws_scheme}://{self.host}:{self.port}/api/events"
        token = base64.b64encode(f"{self._username}:{self._password}".encode()).decode()
        headers = {"Authorization": f"Basic {token}"}
        try:
            async with websockets.connect(uri, additional_headers=headers) as ws:  # type: ignore
                async for raw in ws:
                    try:
                        obj = json.loads(raw)
                    except (ValueError, TypeError):
                        continue
                    if isinstance(obj, dict):
                        yield Event.from_json(obj)
        except BettercapError:
            raise
        except Exception as e:  # pragma: no cover - network/ws failure path
            raise BettercapError(f"event stream failed: {e}") from e
