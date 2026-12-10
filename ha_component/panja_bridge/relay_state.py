"""Relay bit-field arithmetic for RL6/RL8 relay cards.

The wire format is the reason this module exists.  Per the PLC-RL8 firmware
specification (``docs/panja/PLC-RL8_firm.md``), Set Relays carries exactly one
data byte:

    1 Set Relays
    Relays[1] Relay bit-field
    The Least significant bit is relay 1, MSB is relay 8.  1=ON, 0=OFF.

Two consequences follow, and both have bitten this component:

*The payload is one byte, not a channel/state pair.*  Sending
``[channel, state]`` means the card reads ``channel`` as the whole bit-field:
asking for channel 3 energises relays 1 and 2 and never touches 3.

*The byte is absolute, not a delta.*  Every relay the byte does not set is
switched off.  A card can mix unrelated loads -- garage doors beside gas
fireplace valves beside amplifier triggers -- so writing a bare
``1 << (channel - 1)`` turns off everything else on the card as a side effect.

Changing one channel therefore means read-modify-write: take the card's
current field, flip one bit, send the result.  :class:`RelayStateTracker` holds
the "read" half, fed from the state the card reports.

This module deliberately has no Home Assistant imports so it can be tested
without a Home Assistant install.
"""
from __future__ import annotations

RELAY_CHANNEL_MIN = 1
RELAY_CHANNEL_MAX = 8
RELAY_FIELD_MASK = 0xFF


def channel_bit(channel: int) -> int:
    """Return the bit-field value for *channel* alone (1-based).

    Raises ValueError for a channel outside 1..8, rather than silently
    producing a field that addresses the wrong relay or none at all.
    """
    if not RELAY_CHANNEL_MIN <= channel <= RELAY_CHANNEL_MAX:
        raise ValueError(
            f"relay channel {channel} out of range "
            f"{RELAY_CHANNEL_MIN}..{RELAY_CHANNEL_MAX}"
        )
    return 1 << (channel - 1)


def with_channel(bits: int, channel: int, on: bool) -> int:
    """Return *bits* with *channel* set or cleared, leaving the rest alone."""
    bit = channel_bit(channel)
    if on:
        return (bits | bit) & RELAY_FIELD_MASK
    return (bits & ~bit) & RELAY_FIELD_MASK


def is_channel_on(bits: int, channel: int) -> bool:
    """Return True if *channel* is energised in *bits*."""
    return bool(bits & channel_bit(channel))


class RelayStateTracker:
    """Last-known relay bit-field per (device_type, node_id).

    Fed from whatever the card reports -- both its answer to Get Settings and
    any Set Relays seen on the bus, since either states the full field.

    An unknown card reads as 0, which is an admission of ignorance rather
    than a safe base to build a command on: the byte is absolute, so a
    read-modify-write from 0 switches off every other load on the card.
    :meth:`known` tells "all relays off" apart from "never reported", and a
    caller about to write needs that distinction -- see the coordinator's
    ``async_relay_bits``, which asks the card rather than assume.
    """

    def __init__(self) -> None:
        self._bits: dict[tuple[int, int], int] = {}

    def note(self, device_type: int, node_id: int, bits: int) -> None:
        """Record a card's field: one it reported, or one just commanded."""
        self._bits[(int(device_type), int(node_id))] = int(bits) & RELAY_FIELD_MASK

    def relay_bits_for(self, device_type: int, node_id: int) -> int:
        """Return the last-known field for a card, or 0 if never reported.

        0 here means either "every relay off" or "no idea"; :meth:`known`
        separates the two.
        """
        return self._bits.get((int(device_type), int(node_id)), 0)

    def known(self, device_type: int, node_id: int) -> bool:
        """Return True if this card has ever reported its state."""
        return (int(device_type), int(node_id)) in self._bits

    def cards(self) -> list[tuple[int, int]]:
        """Return the cards whose field is currently tracked."""
        return list(self._bits)

    def forget_all(self) -> None:
        """Drop every tracked field.

        For when the tracker can no longer claim to know anything -- the
        link to the bus dropped and came back, say.  While it was down the
        bus carried on without us, so every field is a guess, and a
        read-modify-write on a guess is how an unrelated load on the card
        gets switched off.  Forgetting makes the next write ask.
        """
        self._bits.clear()
