# Open question: TCC function codes disagree with the vendor firmware doc

**Status:** unresolved — needs confirmation against live hardware.
**Affects:** `src/panja/device_types.h` (`FunctionCodeTCC`),
`ha_component/panja_bridge/const.py` (TCC function codes).

## Summary

`FunctionCodeTCC` in `src/panja/device_types.h` disagrees with
`docs/panja/PMB-TCC_firm.md` on four values. Most of the enum matches exactly,
which makes the four outliers look like transcription errors rather than a
different protocol revision — but that has not been verified, so nothing has
been changed.

The most consequential of the four is `STATUS_UPDATE`, which is the message
that reports the device's contact inputs.

## The discrepancy

The firmware document numbers its function IDs in decimal. Converting:

| Doc (decimal) | Doc name | `device_types.h` | Agrees? |
|---|---|---|---|
| 1 | `SEND_AMX` | `kSendAmx = 0x01` | yes |
| 2 | `STOP` | `kLoadAmx = 0x02` | **no** |
| 3 | `LOAD` | `kStop = 0x03` | **no** |
| 4 | `FLASH_LOAD` | `kStopped = 0x04` | **no** |
| 5–13 | `EMIT_RESIDENT` … `SET_POLARITY` | `0x05`–`0x0d` | yes |
| 20 | `SET_FLASH_SETTINGS` | `kSetFlashSettings = 0x14` | yes |
| 30 | `SET_CONTACT_MODE` | `kSetContactMode = 0x1e` | yes |
| **40** | **`STATUS_UPDATE`** | **`kStatusUpdate = 0x1f`** (= 31) | **no — expected `0x28`** |
| 41 | `RESIDENT_CODE_DATA` | *(not defined)* | missing |

`kStopped` has no counterpart in the document's command list; it may be a
response code rather than a command, which would explain part of the offset in
the 2–4 range.

## Why `STATUS_UPDATE` matters

A TCC is not only an IR transmitter. Per `PMB-TCC_firm.md`, function 40
`STATUS_UPDATE` carries:

```
0b0001 = Contact 1 bit
0b0010 = Contact 2 bit
0b0100 = Video sensor bit
```

and function 30 `SET_CONTACT_MODE` selects "fast or slow contact closure
detection" (fast mode as quick as 200 ns).

So the device exposes **two contact inputs and a video sensor** in addition to
four IR output ports. If the daemon matches `STATUS_UPDATE` on `0x1f` while the
hardware sends `0x28`, contact transitions from a TCC are silently dropped.

This also means `PLC-IN7` is not the only source of contact/binary events on
the bus. Code comments currently under-describe the device:

- `src/panja/device_types.h:65` — "TCC (IR blaster) function codes"
- `ha_component/panja_bridge/const.py:32` — "TCC IR transmitter module"

## Why this has not been fixed

Two plausible sources of truth, and they may legitimately differ:

1. The firmware document is **Rev 3.04**; deployed units may run another
   revision.
2. `const.py:135` cites both `PMB-TCC_firm.md` *and* the original Premise
   driver (`premise/panja/PanjaDriver.h`). If the enum came from the driver, it
   may encode real observed firmware behaviour that the document does not
   describe, in which case the code is right and the doc is stale.

Changing the enum on the strength of the document alone risks breaking a path
that currently works against real hardware.

## How to resolve

Capture on the segment while a contact wired to a TCC changes state, and read
the function code off the wire:

- Function code `0x28` observed → the document is correct; fix the enum, add
  `RESIDENT_CODE_DATA` (`0x29`), and re-check codes 2–4.
- Function code `0x1f` observed → the code is correct; annotate the enum
  explaining that it intentionally diverges from the Rev 3.04 document.

The same capture settles codes 2–4 if a `STOP` or `LOAD` is exercised.

Until one of those observations exists, treat both sources as unconfirmed.

## Related naming notes

Vendor naming for these devices is inconsistent, which has already produced one
wrong label in the tooling:

- **`PMB-TCC`** — the firmware document titles it *"PHAST Basic TV Manager"*
  (abbreviated **BTM** throughout), while its own error strings say "TCC is
  busy with other tasks".
- **`PLB-BTC`** — Landmark's bundled device catalog names it *"PHAST Basic
  Television Controller"*. There is **no `PLB-BTC` firmware document** in the
  reference set, so the catalog is the only authoritative source for it.

`tools/parse_landmark.py` previously labelled `PLB-BTC` as "Bluetooth
Controller", which is wrong; it is now "Basic Television Controller".
`PMB-TCC` was absent from that table and is now "Basic TV Manager".
