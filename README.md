# bettertui

![bettertui workflow](https://raw.githubusercontent.com/NPCmillionaire/bettertui/main/docs/bettertui-demo.gif)

A friendlier terminal UI for [bettercap](https://www.bettercap.org/). It doesn't
replace the engine — it drives the real bettercap over its REST API and gives you
live panels and one-key actions instead of a wall of typed module commands.

```
┌ Hosts ───────────────────────────┬ Modules ──────────┐
│ IP            MAC         Name    │ net.probe   ● on  │
│ 192.168.1.1   aa:bb:..   router   │ net.recon   ● on  │
│ 192.168.1.42  de:ad:..   laptop ◄ │ arp.spoof   ○ off │
│ ...                               │ ...               │
├───────────────────────────────────┴───────────────────┤
│ 12:04:33  endpoint.new  192.168.1.42 detected          │  ← event log
├────────────────────────────────────────────────────────┤
│ bettercap command (e.g. net.show) — Enter to run        │  ← raw command bar
└────────────────────────────────────────────────────────┘
 q Quit  r Refresh  s Scan  a ARP spoof  k Stop  n Sniff  / Command
```

## Why

bettercap is powerful but the REPL makes you memorise module names and
`set module.option value` syntax before anything happens. bettertui keeps the
engine and fixes the interface: you *see* what's discovered and what's running,
and the common workflows are single keys. Anything not wired to a key, you can
still type in the command bar — so you never lose the full power of bettercap.

## Architecture

- **Engine:** bettercap, unchanged, started with its `api.rest` module on.
- **Interface (this repo):** a [Textual](https://textual.textualize.io/) app.
  - `api.py` — async `httpx` client: `session()`, `events()`, `run(cmd)`.
  - `app.py` — the TUI: host/module tables, event log, command bar, and a
    `RECIPES` table mapping keypresses to bettercap command chains.

Keeping the two separate means upstream bettercap updates just work, and the UX
can evolve on its own. Same pattern as `wifite` over `aircrack-ng`.

## Setup

```bash
# 1. bettercap must be installed (https://www.bettercap.org/installation/)
# 2. install bettertui
pipx install bettercap-tui            # or: uv tool install bettercap-tui
                                      # add [stream] for WebSocket events: 'bettercap-tui[stream]'

# 3. start bettercap with REST on (root, picks your interface)
sudo ./scripts/start-bettercap.sh wlan0 admin s3cret

# 4. in another terminal, launch the UI
bettertui -u admin -p s3cret
```

Options: `--host`, `--port` (default 8081), `-u/--user`, `-p/--password`,
`--https`, `--poll` (refresh seconds), `--stream` (live events over WebSocket;
see below).

### Live event streaming (optional)

By default the event log is refreshed by polling `/api/events`. Pass `--stream`
to instead consume bettercap's WebSocket event stream for instant updates. It
needs the `websockets` package (`pipx install 'bettercap-tui[stream]'`, or `pip install -e '.[stream]'` from a checkout); if it isn't
installed, or the stream drops, bettertui logs a note and falls back to polling.

### Web GUI

Prefer a browser? `bettertui-web` serves the same dashboard — hosts, modules,
a colour-coded event log, per-host detail with actions, the recipe catalog, and
a command bar — and proxies to bettercap so the browser never holds the
credentials and you don't fight CORS.

```bash
bettertui-web -u admin -p s3cret      # bettercap on localhost:8081
# then open http://127.0.0.1:8088
```

It binds to `127.0.0.1` by default (`--bind`, `--web-port` to change). Anyone
who can reach it can drive bettercap, so only expose it on a trusted interface.

## Keys

| Key | Action |
|-----|--------|
| `s` | Toggle active host scan (`net.probe`) |
| `a` | ARP-spoof the selected host |
| `k` | Stop ARP spoofing |
| `n` | Toggle sniffer (`net.sniff`) |
| `Enter` | Open the selected host's detail view (info, ports, per-host actions) |
| `w` | Open the recipe/wizard catalog |
| `r` | Refresh now |
| `c` | Clear the event log |
| `/` | Jump to the command bar |
| `q` | Quit |

Select a host with ↑/↓ in the Hosts panel before using `a` or a host-scoped recipe.

### Recipe catalog (`w`)

Press `w` for a catalog of guided workflows — the fuller set behind the
single-key actions. Pick one and the wizard prompts for whatever it needs
(prefilling the selected host), shows the exact bettercap commands it will run,
and only fires them when you confirm. Recipes are tagged **safe** (observe only)
or **intrusive** (touches other hosts). Current catalog:

- **LAN recon** — `net.recon` + `net.probe` to discover hosts
- **Port scan a host** — SYN-scan the selected host's common ports
- **MITM a host** — ARP-spoof the selected host and start the sniffer
- **Sniff credentials** — sniffer with bettercap's credential parsers on
- **DNS-spoof a host** — answer a host's lookups with an address you choose
- **Cut a host off (ARP ban)** — ARP-ban the selected host off the network
- **Sniff with a BPF filter** — sniffer limited to a libpcap/BPF expression
- **Capture WPA handshake** — Wi-Fi recon + deauth to force a re-handshake
- **Wi-Fi recon / Stop Wi-Fi recon** — passive AP/client discovery
- **Stop all active attacks** — turn off arp.spoof, arp.ban, dns.spoof, sniffer

The catalog lives in `bettertui/recipes.py` as plain data; adding a `Recipe`
there makes it appear in the wizard.

## Scope / responsible use

ARP spoofing and sniffing are intrusive. Only run them against networks you own
or are explicitly authorised to test.

## Tests

```bash
pip install -e '.[dev]'
pytest                 # unit + Textual-pilot + web-server tests
python smoke_test.py   # headless end-to-end against a fake bettercap
```

## Recording the demo GIF

The GIF at the top is generated — no screen recorder, no real bettercap. The
script spins up an in-process fake bettercap that reacts to commands, drives the
TUI through a scripted workflow with Textual's pilot, and rasterises Textual's
own SVG snapshots into a GIF.

```bash
pip install cairosvg Pillow        # rasteriser (needs system libcairo)
python scripts/record_demo.py      # -> docs/bettertui-demo.gif
```

## Status

Working: live hosts/modules/events, scan + ARP + sniff + ban recipes, raw
command bar, the recipe/wizard catalog (`w`), a per-host detail view (`Enter`),
optional WebSocket event streaming (`--stream`), and a browser dashboard
(`bettertui-web`). All covered by the pytest suite.
