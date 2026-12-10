#!/usr/bin/env python3
"""Merge the active project overlay's neuron_ids.json (primary) with its
devices.json (PPJ room/zone) into the overlay's device_cache.json, keyed by
neuron_id with subnet+node as fallback.

Also propagates sub-device metadata (contacts, zones, channels) from the PPJ-parsed
device data (the overlay's devices_ppj.json) into the cache entries for PLC-IN7,
PLB-AS16, and PLC-RL8 devices.

The merged cache is also written to ha_component/panja_bridge/device_cache.json
(gitignored) as the runtime copy for the HA component.  The bundled
example_device_cache.json is never overwritten.

The overlay is resolved by $PANJA_PROJECT_DIR, then .env, then auto-discovery of
a single directory under projects/ — see
docs/architecture/project-overlay-config.md.  Running without a resolvable
overlay is an error.

Usage:
    python3 tools/merge_device_cache.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from _project import ProjectOverlayError, require_project_dir

REPO_ROOT = Path(__file__).resolve().parent.parent

# The active overlay is resolved lazily (in main()), not at import time: this
# module must stay importable with no overlay selected, but *running* it without
# one has to fail loudly.  It previously defaulted to projects/example, a path
# that does not exist — see docs/architecture/project-overlay-config.md.

# Path to the runtime copy of the cache inside the HA component directory.
# Site caches are written to device_cache.json (gitignored) so real project
# data can never overwrite the bundled example_device_cache.json.
HA_CACHE_PATH = REPO_ROOT / "ha_component" / "panja_bridge" / "device_cache.json"

# Fields the project-to-cache join reads off a project record.  Two records
# sharing a name are interchangeable exactly when they agree on these.
PROJECT_JOIN_FIELDS = ("room", "floor", "load_type")


def _join_signature(dev: dict) -> tuple:
    return tuple(dev.get(f) for f in PROJECT_JOIN_FIELDS)


def ambiguous_project_names(ppj_data: dict) -> dict[str, list[dict]]:
    """Name key → the records under it, for names the join cannot resolve.

    Only names held by two or more records that DISAGREE on
    ``PROJECT_JOIN_FIELDS`` are returned.  Duplicates that agree are left out:
    which one wins cannot change the result, so reporting them would be noise.
    """
    by_name: dict[str, list[dict]] = {}
    for dev in ppj_data.get("devices", []):
        name = dev.get("name", "")
        if name:
            by_name.setdefault(name.strip().lower(), []).append(dev)
    return {key: records for key, records in by_name.items()
            if len({_join_signature(d) for d in records}) > 1}


def build_ppj_name_lookup(ppj_data: dict) -> dict[str, dict]:
    """Build a name → ppj_device mapping for MLC load_type resolution.

    PPJ node addresses are unreliable for subnet/node matching, but device
    names are stable and can be used to retrieve the load_type field added
    by parse_landmark.py for PLL-MLC devices.

    Name matching is case-insensitive and strips surrounding whitespace to
    handle minor naming inconsistencies between the neuron_ids list and the
    PPJ binary (e.g. trailing spaces in some PPJ device names).

    A name held by two or more records that disagree on the joined fields is
    OMITTED. A dict would otherwise keep whichever was read last and attach
    its area, floor or load_type to the device with nothing recording that a
    choice was made -- and load_type decides whether Home Assistant creates a
    light or a switch entity. Callers report the omissions via
    ``ambiguous_project_names``.
    """
    ambiguous = ambiguous_project_names(ppj_data)
    lookup: dict[str, dict] = {}
    for dev in ppj_data.get("devices", []):
        name = dev.get("name", "")
        if name:
            key = name.strip().lower()
            if key not in ambiguous:
                lookup[key] = dev
    return lookup


# PHAST-only device type codes that are not in the neuron_ids.json
# (they don't have Lon/Neuron IDs) but need to appear in the device cache.
_PHAST_ONLY_TYPE_CODES = {"PLC-IN7", "PLB-AS16", "PLC-RL8"}


def build_cache(
    neuron_data: dict,
    ppj_data: dict,
    ppj_full_data: dict | None = None,
) -> tuple[list[dict], list[str]]:
    """Return (cache_entries, unmapped_device_names)."""
    ppj_name_lookup = build_ppj_name_lookup(ppj_data)
    ppj_full_name_lookup = build_ppj_name_lookup(ppj_full_data or {})
    # Names dropped from either lookup because the project disagrees with
    # itself about them. Merged by key so a name ambiguous in both inputs is
    # reported once.
    ambiguous_names: dict[str, list[dict]] = {
        **ambiguous_project_names(ppj_data),
        **ambiguous_project_names(ppj_full_data or {}),
    }
    cache: list[dict] = []
    unmapped: list[str] = []
    # (name, subnet, slot, reason) -- reason selects the warning text below.
    collisions: list[tuple[str, int, int, str]] = []
    contested_report: list[list[dict]] = []

    # ── Phase 1: neuron_id-based devices ──────────────────────────────────
    for dev in neuron_data.get("devices", []):
        name: str = dev["name"]
        subnet: int = int(dev["subnet"])
        node: int = int(dev["node"])
        neuron_id: str = dev["neuron_id"]
        fw_version: str = dev.get("fw", dev.get("fw_version", ""))

        # The area is the room the project file records for this device, not
        # a guess from its name. A name describes what a fixture does, and
        # a fixture named for what it lights is routinely assigned to a quite
        # different room: the stair light named for the stairs belongs to the
        # landing. The file knows that difference and a name cannot.
        #
        # Joined by NAME, as load_type already is. The project file's address
        # field is a bus slot and not a node, so joining these two sources on
        # an address is unsound; see the bus_slot tests.
        #
        # Read from BOTH project inputs, enriched first. The parser sets room
        # and floor in its default path, so the mandatory devices.json already
        # carries them, and the optional devices_ppj.json is that same output
        # plus contacts/zones/channels. Resolving only from the optional file
        # would leave every device unplaced for anyone running the documented
        # default workflow -- parse_landmark.py with no sub-device flags, then
        # this script -- which is the one thing this join exists to do.
        ppj_key = name.strip().lower()
        ppj_entry = ppj_name_lookup.get(ppj_key) or {}
        ppj_full_entry = ppj_full_name_lookup.get(ppj_key) or {}
        area: str | None = (ppj_full_entry.get("room")
                            or ppj_entry.get("room") or None)
        floor: str | None = (ppj_full_entry.get("floor")
                             or ppj_entry.get("floor") or None)

        if not area:
            # No invented fallback. A device the file places in no room --
            # equipment-rack hardware, mostly -- gets no area, because an
            # area nobody recorded is a guess, and a wrong guess in Home
            # Assistant is harder to notice than a missing one.
            unmapped.append(name)

        entry: dict = {
            "neuron_id": neuron_id,
            "name": name,
            "subnet": subnet,
            "node": node,
            "fw_version": fw_version,
        }
        if area:
            entry["area"] = area
        if floor:
            # Home Assistant assigns floors in its own UI -- DeviceInfo has no
            # suggested_floor -- so this is recorded for reference, not
            # consumed by the integration.
            entry["floor"] = floor

        # Propagate load_type from PPJ for MLC devices.
        # Only MLC devices have the load_type field in the PPJ data;
        # non-MLC devices will not have it and it is intentionally omitted.
        if "load_type" in ppj_entry:
            entry["load_type"] = ppj_entry["load_type"]

        cache.append(entry)

    # ── Phase 2: PHAST-only devices (IN7 / AS16 / RL8) ───────────────────
    # These devices do NOT have Neuron IDs and are absent from neuron_ids.json.
    # They are added directly from the PPJ data so that binary_sensor.py and
    # media_player.py can locate their contacts/zones/channels via lookup_by_node.
    if ppj_full_data:
        # PHAST-only devices are added as their OWN entries and are never
        # merged into a neuron device's entry.
        #
        # The only address the project file carries for them is a bus slot,
        # and a slot is not a node address: every device on a hub shares its
        # slot number, while node addresses are per-device. Testing a slot
        # against phase 1's wire node addresses is therefore a coincidence
        # test, and on a real project it fired twice -- two dimmers were given
        # an IN7's and an RL8's type_code and sub-devices because their node
        # numbers happened to equal those modules' slot numbers, and the real
        # modules never made it into the cache at all. The garage-door covers
        # that depend on those contacts were silently never created.
        #
        # Attach sub-device data to the device that already exists, matched
        # by NAME. The modules usually appear in phase 1 too, with their real
        # neuron ID and the node address read off the wire; the project file
        # knows their contacts and zones but only a bus slot. Matching on the
        # slot instead produced both failures this replaces: a duplicate
        # entry addressed by a slot, and -- when that slot happened to equal
        # some other device's node -- the sub-device data being written onto
        # that unrelated device.
        #
        # Names are normalised because the two sources disagree on spacing
        # for at least one module.
        # Two stages, because they disagree about spacing in two different
        # ways: collapsing runs of spaces settles a name typed with a doubled
        # space, but an AS16's matrix size is written "16x16" in one source
        # and "16 x 16" in the other, where the spaces are inserted rather
        # than doubled. The squashed form is only consulted when the
        # collapsed form misses, so it can relax a match but never override
        # a better one.
        def _norm(value: str) -> str:
            return " ".join(value.split()).strip().lower()

        def _squash(value: str) -> str:
            return "".join(value.split()).lower()

        by_name = {_norm(e["name"]): e for e in cache if e.get("name")}
        by_squash = {_squash(e["name"]): e for e in cache if e.get("name")}
        wire_nodes = {(e["subnet"], e["node"]) for e in cache if "node" in e}

        def _match(dev: dict) -> dict | None:
            return (by_name.get(_norm(dev["name"]))
                    or by_squash.get(_squash(dev["name"])))

        phast_only = [d for d in ppj_full_data.get("devices", [])
                      if d.get("type_code", "") in _PHAST_ONLY_TYPE_CODES]

        # Two unmatched modules on one slot make that slot an address for
        # neither of them -- the usual case, since a slot is shared by
        # construction. wire_nodes knows only phase 1's addresses, and it is
        # built before this loop, so on its own it cannot see that second
        # claim: the first module would be handed the slot as its "node" and
        # the second would be written with the identical value, which is the
        # "last one loaded owns the address" clobber in device_names.py's
        # _BY_NODE that this phase exists to prevent. Counting the claims
        # up front is what lets both be reported instead of one winning.
        # Matching is decided here too, and is safe to decide early: both
        # name indexes are built from phase 1 and this loop never adds to
        # them, so a device's matched/unmatched status cannot change as the
        # loop runs.
        # Two project records matching ONE wire device is the name join's
        # version of the shared-slot collision below, and it used to be the
        # silent half: the second match simply overwrote the first's
        # type_code and sub-devices. Which record is right is not a question
        # the inputs answer -- and the squashed fallback join can over-match --
        # so two claims means neither is trustworthy. Counted up front, like
        # the slot claims, so the outcome cannot depend on which record the
        # parser happened to emit first.
        name_claims: dict[int, list[dict]] = {}
        for _d in phast_only:
            _m = _match(_d)
            if _m is not None:
                name_claims.setdefault(id(_m), []).append(_d)
        contested = {
            entry_id: claims
            for entry_id, claims in name_claims.items() if len(claims) > 1
        }
        contested_report.extend(contested.values())

        slot_claims: Counter[tuple[int, int]] = Counter(
            (int(d.get("subnet", 0)), int(d.get("bus_slot", 0)))
            for d in phast_only if _match(d) is None
        )

        for dev in phast_only:
            tc = dev["type_code"]

            subnet = int(dev.get("subnet", 0))
            slot = int(dev.get("bus_slot", 0))
            sub_data = {k: dev[k] for k in ("contacts", "zones", "channels")
                        if k in dev}

            existing = _match(dev)
            if existing is not None and id(existing) in contested:
                # Reported once below, naming every claimant. Phase 1's wire
                # identity for this device is left exactly as it was.
                continue
            if existing is not None:
                # The real device, with the address the hardware answers to.
                existing["type_code"] = tc
                existing["bus_slot"] = slot
                existing.update(sub_data)
                continue

            # Not commissioned on the wire, so no real address is known for
            # it anywhere. Publish the slot as "node" only where it collides
            # with nothing -- neither a phase-1 wire address nor another
            # unmatched module's slot: where it collides it is provably not
            # this device's address, and writing it would hand this entry an
            # address that resolves to some other device.
            entry: dict = {
                "neuron_id": "",
                "name": dev["name"],
                "subnet": subnet,
                "bus_slot": slot,
                "fw_version": "",
                "type_code": tc,
            }
            room = dev.get("room", "")
            if room:
                entry["area"] = room
            floor = dev.get("floor", "")
            if floor:
                # Recorded for reference, as in phase 1: Home Assistant has no
                # suggested_floor, so the integration does not consume it.
                entry["floor"] = floor
            entry.update(sub_data)
            if (subnet, slot) in wire_nodes:
                collisions.append((dev["name"], subnet, slot, "wire"))
            elif slot_claims[(subnet, slot)] > 1:
                collisions.append((dev["name"], subnet, slot, "shared"))
            else:
                entry["node"] = slot
            cache.append(entry)

    _tail = ("Its real node address is not in the project file, so no 'node' "
             "was written for it and anything that looks it up by address "
             "will not find it.")
    for claims in contested_report:
        names = ', '.join(sorted(
            f"{c.get('type_code', '?')} on subnet {int(c.get('subnet', 0))}, "
            f"slot {int(c.get('bus_slot', 0))}" for c in claims))
        print(f"WARNING: {claims[0]['name']!r} is claimed by "
              f"{len(claims)} project records ({names}). Nothing in the "
              f"inputs says which is right, so neither was applied and this "
              f"device has no type_code or sub-devices. Rename the records "
              f"so each matches one device, or remove the stale one.")

    for key, records in sorted(ambiguous_names.items()):
        shown = records[0].get("name", key)
        clashes = []
        for field in PROJECT_JOIN_FIELDS:
            values = {d.get(field) for d in records}
            if len(values) > 1:
                clashes.append(
                    f"{field}=" + "/".join(
                        repr(v) for v in sorted(values, key=lambda x: (x is None, str(x)))
                    )
                )
        print(f"WARNING: {shown!r} names {len(records)} project records that "
              f"disagree ({'; '.join(clashes)}). Nothing in the inputs says "
              f"which applies, so none was: this device has no area, floor or "
              f"load_type from the project. Rename the records so each matches "
              f"one device, or remove the stale one.")

    for nm, sn, sl, reason in collisions:
        if reason == "wire":
            print(f"WARNING: {nm!r} sits on subnet {sn}, slot {sl}, which is "
                  f"already the wire node address of another device. {_tail}")
        else:
            print(f"WARNING: {nm!r} shares subnet {sn}, slot {sl} with another "
                  f"module that is also absent from the wire data, so the slot "
                  f"is an address for neither of them. {_tail}")

    return cache, unmapped


def main() -> int:
    # Site data is mandatory here, so an unresolved overlay is fatal.
    project = require_project_dir()
    neuron_ids_path = project / "neuron_ids.json"
    ppj_devices_path = project / "devices.json"
    ppj_full_path = project / "devices_ppj.json"
    output_path = project / "device_cache.json"
    print(f"Project overlay: {project}")

    print(f"Reading {neuron_ids_path}")
    with neuron_ids_path.open() as fh:
        neuron_data = json.load(fh)

    print(f"Reading {ppj_devices_path}")
    with ppj_devices_path.open() as fh:
        ppj_data = json.load(fh)

    # Load the fully-enriched PPJ device data (with contacts/zones/channels) if it exists.
    ppj_full_data: dict | None = None
    if ppj_full_path.exists():
        print(f"Reading {ppj_full_path} (sub-device metadata)")
        with ppj_full_path.open() as fh:
            ppj_full_data = json.load(fh)
    else:
        print(f"NOTE: {ppj_full_path} not found — sub-device metadata will not be included.")
        print("      Run: python3 tools/parse_landmark.py <file.ppj> --contacts --zones --channels")
        print(f"           -o {ppj_full_path}")

    cache, unmapped = build_cache(neuron_data, ppj_data, ppj_full_data)

    output = {
        "source": "Merged from example_neuron_ids.json + example_devices.json",
        "note": (
            "Keyed by neuron_id (primary). "
            "subnet+node usable as fallback. "
            "'area' field intended for HA DeviceInfo.suggested_area."
        ),
        "device_count": len(cache),
        "devices": cache,
    }

    print(f"Writing {output_path}")
    with output_path.open("w") as fh:
        json.dump(output, fh, indent=2)
    print(f"  → {len(cache)} entries written")

    # Also write the runtime copy into the HA component directory.
    if HA_CACHE_PATH.parent.exists():
        print(f"Writing runtime copy to {HA_CACHE_PATH}")
        with HA_CACHE_PATH.open("w") as fh:
            json.dump(output, fh, indent=2)
    else:
        print(f"NOTE: HA component directory not found at {HA_CACHE_PATH.parent}; skipping runtime copy.")

    if unmapped:
        print(f"\nWARNING: {len(unmapped)} device(s) could not be mapped to an area:")
        for name in unmapped:
            print(f"  - {name!r}")
    else:
        print("\nAll devices mapped to an area. ✓")

    # Summary of sub-device data included
    n_contacts = sum(1 for e in cache if 'contacts' in e)
    n_zones    = sum(1 for e in cache if 'zones' in e)
    n_channels = sum(1 for e in cache if 'channels' in e)
    if n_contacts or n_zones or n_channels:
        print(f"\nSub-device metadata:")
        if n_contacts:
            print(f"  {n_contacts} IN7 device(s) with contacts")
        if n_zones:
            print(f"  {n_zones} AS16 device(s) with zones")
        if n_channels:
            print(f"  {n_channels} RL8 device(s) with channels")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ProjectOverlayError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
