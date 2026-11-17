"""Per-host detail modal.

Opened with Enter on a row in the Hosts panel. Shows what bettercap knows
about one host (identity, timings, discovered ports) and offers the host-scoped
actions as buttons. It never talks to bettercap itself: it dismisses with an
action id, and the app fires the matching command chain through `_fire`.
"""

from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static

from .api import Host

# Actions a host-detail button can request. The app maps these to recipes.
ACT_SCAN = "port_scan"
ACT_ARP = "arp_spoof"
ACT_MITM = "mitm"
ACT_STOP = "arp_stop"


class HostDetail(ModalScreen[str | None]):
    """Show one host. Dismisses with an action id (above) or None."""

    BINDINGS = [Binding("escape", "cancel", "Close")]

    def __init__(self, host: Host) -> None:
        super().__init__()
        self.host = host

    def compose(self) -> ComposeResult:
        h = self.host
        with Vertical(id="detail-box"):
            yield Static(f"[b]{h.ip}[/]  [dim]{h.mac}[/]", classes="wizard-title")

            rows = [
                ("Name", h.name or "—"),
                ("Vendor", h.vendor or "—"),
                ("Status", "[green]alive[/]" if h.alive else "[dim]offline[/]"),
                ("First seen", h.first_seen or "—"),
                ("Last seen", h.last_seen or "—"),
            ]
            for label, value in rows:
                yield Static(f"[b]{label}:[/] {value}", classes="detail-row")

            ports = h.ports
            if ports:
                yield Static("[b]Open ports:[/] " + ", ".join(ports), classes="detail-row")
            else:
                yield Static(
                    "[b]Open ports:[/] [dim]none known — run a port scan[/]",
                    classes="detail-row",
                )

            yield Static("Actions:", classes="wizard-field-label")
            with Horizontal(id="detail-buttons"):
                yield Button("Port scan", id=ACT_SCAN)
                yield Button("ARP spoof", variant="warning", id=ACT_ARP)
                yield Button("MITM + sniff", variant="warning", id=ACT_MITM)
                yield Button("Stop spoof", id=ACT_STOP)
                yield Button("Close", id="close")

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        self.dismiss(None if bid == "close" else bid)

    def action_cancel(self) -> None:
        self.dismiss(None)
