"""Unit tests for the parsers in bettertui.api (no network)."""

from bettertui.api import Event, Host, Module, Session


def test_host_fields_and_fallbacks():
    h = Host.from_json({"ipv4": "10.0.0.5", "mac": "aa:bb", "hostname": "box", "vendor": "Acme"})
    assert (h.ip, h.mac, h.name, h.vendor) == ("10.0.0.5", "aa:bb", "box", "Acme")
    # Legacy key fallbacks.
    h2 = Host.from_json({"ip": "10.0.0.6", "name": "old"})
    assert h2.ip == "10.0.0.6" and h2.name == "old"


def test_host_ports_from_flat_meta():
    h = Host.from_json({"ipv4": "10.0.0.5", "meta": {"tcp/443": "", "tcp/80": "http", "note": "x"}})
    assert h.ports == ["tcp/80", "tcp/443"]  # sorted by proto then numeric port
    assert "note" in h.meta


def test_host_ports_from_values_meta():
    h = Host.from_json({"ipv4": "10.0.0.5", "meta": {"values": {"tcp/22": "ssh"}}})
    assert h.ports == ["tcp/22"]


def test_host_ports_empty_when_no_meta():
    assert Host.from_json({"ipv4": "10.0.0.5"}).ports == []


def test_module_running():
    assert Module.from_json({"name": "net.probe", "running": True}).running is True
    assert Module.from_json({"name": "x"}).running is False


def test_event_message_shapes():
    assert Event.from_json({"message": "hi"}).message == "hi"
    assert Event.from_json({"data": {"message": "deep"}}).message == "deep"
    assert Event.from_json({"data": "flat"}).message == "flat"
    assert Event.from_json({}).message == ""


def test_event_severity():
    assert Event(tag="sys.log.error").severity == "error"
    assert Event(tag="arp.spoof").severity == "warn"
    assert Event(tag="endpoint.new").severity == "good"
    assert Event(tag="mod.started").severity == "info"


def test_session_parsing():
    s = Session.from_json(
        {
            "version": "2.33",
            "interface": {"ipv4": "192.168.0.2"},
            "gateway": {"ipv4": "192.168.0.1"},
            "modules": [{"name": "net.recon", "running": True}],
            "lan": {"hosts": [{"ipv4": "192.168.0.10"}]},
        }
    )
    assert s.version == "2.33"
    assert s.iface == "192.168.0.2" and s.gateway == "192.168.0.1"
    assert len(s.hosts) == 1 and len(s.modules) == 1


def test_session_tolerates_missing_sections():
    s = Session.from_json({})
    assert s.hosts == [] and s.modules == [] and s.iface == ""
