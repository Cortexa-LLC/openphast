"""Tests for the Landmark device-type code to name mapping.

The labels in ``DEVICE_TYPE_NAMES`` are the only place a PHAST product code is
turned into something human-readable, and they feed the extracted project JSON
that overlays carry.  A wrong label is therefore copied into generated data and
survives there until someone notices: ``PLB-BTC`` was labelled "Bluetooth
Controller" for exactly that reason.

Authoritative sources for these names, in order of preference:

* the device's own firmware document under ``docs/panja/`` — its title line;
* Landmark's bundled device catalog (``Landmark.mdb``), for codes that have no
  firmware document, such as ``PLB-BTC``.

Both are vendor material rather than inference, so these assertions are pinned
to them and should only change if the vendor source is shown to say otherwise.
"""
from __future__ import annotations

import pytest

from parse_landmark import DEVICE_TYPE_NAMES


class TestVendorNames:
    """Labels that have been checked against a vendor source."""

    @pytest.mark.parametrize(
        ("code", "name"),
        [
            # Landmark.mdb catalog: "PHAST Basic Television Controller".
            # Not a Bluetooth device; landmark-file-format.md groups it with
            # PLC-IROUT IR Output under device type 56.
            ("PLB-BTC", "Basic Television Controller"),
            # docs/panja/PMB-TCC_firm.md title: "PHAST Basic TV Manager".
            # The document abbreviates it BTM; its error strings say "TCC".
            ("PMB-TCC", "Basic TV Manager"),
        ],
    )
    def test_label_matches_vendor_source(self, code: str, name: str) -> None:
        assert DEVICE_TYPE_NAMES[code] == name

    def test_no_label_claims_bluetooth(self) -> None:
        """No PHAST device of this era speaks Bluetooth.

        Guards against the specific regression that prompted these tests.
        """
        offenders = {
            code: label
            for code, label in DEVICE_TYPE_NAMES.items()
            if "bluetooth" in label.lower()
        }
        assert not offenders, f"implausible Bluetooth labels: {offenders}"


class TestTableShape:
    """Invariants that hold for every entry."""

    def test_codes_use_the_vendor_prefix_form(self) -> None:
        """Codes are PL<x>-<model> or PM<x>-<model>, as the documents write them."""
        bad = [c for c in DEVICE_TYPE_NAMES if not c[:2] in ("PL", "PM") or "-" not in c]
        assert not bad, f"unexpected device code form: {bad}"

    def test_labels_are_non_empty_and_distinct(self) -> None:
        assert all(label.strip() for label in DEVICE_TYPE_NAMES.values())
        duplicates = {
            label
            for label in DEVICE_TYPE_NAMES.values()
            if list(DEVICE_TYPE_NAMES.values()).count(label) > 1
        }
        assert not duplicates, f"two codes share a label: {duplicates}"

    def test_mcu_label_is_the_known_prefix_exception(self) -> None:
        """PLC-MCU is the one label that repeats the vendor's "PHAST " prefix.

        Every other entry drops it, so this is an inconsistency rather than a
        convention.  It is pinned rather than corrected because the label is
        copied verbatim into generated overlay JSON, so changing it is a data
        migration and not a cosmetic edit.  If that migration is ever done,
        delete this test rather than loosening it.
        """
        prefixed = sorted(
            c for c, l in DEVICE_TYPE_NAMES.items() if l.lower().startswith("phast ")
        )
        assert prefixed == ["PLC-MCU"]
