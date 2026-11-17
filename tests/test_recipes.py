"""Catalog-integrity and resolution tests for bettertui.recipes."""

import re
import string

import pytest

from bettertui.recipes import CATALOG, INTRUSIVE, SAFE, by_id

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _placeholders(steps):
    out = set()
    for step in steps:
        out.update(m for m in _PLACEHOLDER.findall(step))
    return out


def test_ids_unique():
    ids = [r.id for r in CATALOG]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("recipe", CATALOG, ids=lambda r: r.id)
def test_danger_is_valid(recipe):
    assert recipe.danger in (SAFE, INTRUSIVE)
    assert recipe.intrusive == (recipe.danger == INTRUSIVE)


@pytest.mark.parametrize("recipe", CATALOG, ids=lambda r: r.id)
def test_every_placeholder_is_satisfiable(recipe):
    """Each {name} in a step must be 'ip' (host) or a declared param key."""
    allowed = {p.key for p in recipe.params}
    if recipe.needs_host:
        allowed.add("ip")
    assert _placeholders(recipe.steps) <= allowed, recipe.id


@pytest.mark.parametrize("recipe", CATALOG, ids=lambda r: r.id)
def test_needs_host_uses_ip(recipe):
    """A host-scoped recipe should actually reference {ip} somewhere."""
    if recipe.needs_host:
        assert "ip" in _placeholders(recipe.steps), recipe.id


def test_resolve_fills_placeholders():
    r = by_id("dns_spoof")
    cmds = r.resolve({"ip": "1.2.3.4", "domain": "ex.com", "address": "9.9.9.9"})
    assert "set dns.spoof.domains ex.com" in cmds
    assert "set arp.spoof.targets 1.2.3.4" in cmds
    assert not any("{" in c for c in cmds)


def test_resolve_missing_value_raises():
    r = by_id("port_scan")
    with pytest.raises(KeyError):
        r.resolve({})  # no 'ip'


def test_by_id_unknown_is_none():
    assert by_id("does-not-exist") is None


def test_new_recipes_present():
    for rid in ("arp_ban", "sniff_filter", "wifi_recon", "stop_wifi"):
        assert by_id(rid) is not None, rid
