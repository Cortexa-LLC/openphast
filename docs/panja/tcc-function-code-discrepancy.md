# Open question: TCC function codes disagree with the vendor firmware doc

**Status:** unresolved — needs confirmation against live hardware.
**Affects:** `src/panja/device_types.h` (`FunctionCodeTCC`),
`ha_component/panja_bridge/const.py` (TCC function codes).

## Summary

`FunctionCodeTCC` in `src/panja/device_types.h` disagrees with
`docs/panja/PMB-TCC_firm.md` on four values. Nothing has been changed, because
there is a plausible benign explanation for the most alarming of them.

## Two namespaces, not one

The firmware document defines function IDs in **two separate directions**, and
conflating them is easy:

| Document section | Line | IDs | Direction |
|---|---|---|---|
| "PHAST To BTM Function IDs" | `PMB-TCC_firm.md:4` | 1–30 | host → device (commands) |
| "BTM To PHAST Function IDs" | `PMB-TCC_firm.md:321` | 40, 41 | device → host (reports) |

`FunctionCodeTCC` is a single flat enum covering both. That matters for the
comparison below: every value that *matches* is host-to-device, and both values
that *disagree at the high end* are device-to-host. Two directions may simply
number their messages independently, in which case `STATUS_UPDATE = 40` and
`kStatusUpdate = 0x1f` need not describe the same byte at all.

## The discrepancy

The document numbers its function IDs in decimal. Converting:

| Doc (decimal) | Doc name | Direction | `device_types.h` | Agrees? |
|---|---|---|---|---|
| 1 | `SEND_AMX` | → device | `kSendAmx = 0x01` | yes |
| 2 | `STOP` | → device | `kLoadAmx = 0x02` | **no** |
| 3 | `LOAD` | → device | `kStop = 0x03` | **no** |
| 4 | `FLASH_LOAD` | → device | `kStopped = 0x04` | **no** |
| 5–13 | `EMIT_RESIDENT` … `SET_POLARITY` | → device | `0x05`–`0x0d` | yes |
| 20 | `SET_FLASH_SETTINGS` | → device | `kSetFlashSettings = 0x14` | yes |
| 30 | `SET_CONTACT_MODE` | → device | `kSetContactMode = 0x1e` | yes |
| 40 | `STATUS_UPDATE` | ← device | `kStatusUpdate = 0x1f` (= 31) | unclear |
| 41 | `RESIDENT_CODE_DATA` | ← device | *(not defined)* | missing |

`kStopped` has no counterpart in the host-to-device list; it may be a response
rather than a command, which would explain part of the offset across 2–4.

## Why `STATUS_UPDATE` matters

A TCC is not only an IR transmitter. Function 40 reports, in full:

```
Data[0] IRInFunction   0=INVALID 1=IR_START 2=IR_END
                       3=START_RESIDENT 4=IR_END_RESIDENT
Data[1] IRInData       Remote control button ID number
Data[2] bIOChanged     0 = IO unchanged, 1 = new IO has occurred
Data[3] CurrentIO      Current IO. Valid regardless of Data[2].
                         0b0001 = Contact 1 bit
                         0b0010 = Contact 2 bit
                         0b0100 = Video sensor bit
                         0b1000 = Switch bit
Data[4] FlashStatus    0 = no new information, 20 = FLASH_WRITE_DONE, ...
```

So the device exposes **two contact inputs, a video sensor and a switch input**,
reports an **edge flag** (`bIOChanged`) separately from current state, and also
*receives* IR — `IRInData` carries a decoded remote-control button ID. Four
input bits, not three: anyone decoding `CurrentIO` from an incomplete copy of
this table will mask off bit 3 and silently lose the switch.

Whatever byte carries function 40, if the daemon matches it on the wrong value
then contact transitions, switch changes and inbound IR button presses from a
TCC are all dropped.

This also means `PLC-IN7` is not the only source of contact/binary events on
the bus. Code comments currently under-describe the device:

- `src/panja/device_types.h:65` — "TCC (IR blaster) function codes"
- `ha_component/panja_bridge/const.py:32` — "TCC IR transmitter module"

## Why this has not been fixed

Three plausible explanations, and they are not distinguishable from documents
alone:

1. **The two directions number independently.** `STATUS_UPDATE` is
   device-to-host; the host-to-device values that match run only to 30. A
   device-to-host `0x1f` and a document's "40" may both be right.
2. **Revision drift.** The document is **Rev 3.04**; deployed units may run
   another revision.
3. **Transcription error.** `const.py:135` cites both `PMB-TCC_firm.md` *and*
   the original Premise driver (`premise/panja/PanjaDriver.h`). If the enum came
   from the driver it may encode observed firmware behaviour; if it came from
   the document, 40 decimal should have been `0x28`.

Changing the enum on the strength of the document alone risks breaking a path
that currently works against real hardware.

## How to resolve

Capture on the segment while a contact, the switch, or an IR remote triggers a
TCC, and read the function code off the wire:

- `0x28` observed → the document's numbering applies literally; fix the enum
  and re-check 2–4.
- `0x1f` observed → the enum is right and the directions number independently;
  annotate the enum to say so.

Either way, keep the two directions distinct. If `RESIDENT_CODE_DATA` (41) is
added, it belongs in a separate device-to-host enum rather than appended to
`FunctionCodeTCC`, which would otherwise mix command and report namespaces in
one type.

The same capture settles codes 2–4 if a `STOP` or `LOAD` is exercised.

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
