# Running the original Landmark software on 64-bit Windows

Landmark is the Panja/AMX PHAST authoring and diagnostic application. It speaks
IPX to the MCUs, which historically meant keeping a 32-bit Windows install
alive purely for the NWLink protocol stack.

This document describes running it directly on Windows 10/11 x64, with no VM
and no kernel protocol driver, by substituting IPX in userspace.

It is independent of `panja-bridge`: nothing here is required to build, deploy
or run the daemon, and the daemon is not required here.

## Why there is no native IPX option

Enabling the in-box IPX stack on x64 Windows is not possible, and the usual
Windows 7 recipe does not transfer:

- The Windows 7 method works by importing the Windows XP-era `nwlnkipx.sys`,
  `nwlnkspx.sys`, `nwlnknb.sys` and `netnwlnk.inf`. Those binaries are
  **i386-only**. Microsoft never shipped an x64 NWLink — its documentation
  states that Client Service for NetWare is unavailable on 64-bit Windows XP
  and Server 2003 because NWLink itself is not provided there. There is no
  64-bit file to import.
- Even given such a binary, x64 kernel-mode driver signature enforcement would
  reject an unsigned 2001-vintage protocol driver. Working around that means
  disabling Secure Boot permanently.
- No open-source IPX protocol driver exists for Windows. Nobody has written an
  NDIS 6 IPX transport, so there is no third-party stack to install either.

The workable approach is therefore userspace: a Winsock shim that converts the
application's IPX calls into raw Ethernet frames through a packet-capture
driver.

## Why it works for this application

Two properties make Landmark a good fit:

1. **It is a 32-bit i386 PE** with a GUI subsystem — no 16-bit code, so it runs
   under WOW64 on x64 Windows. Its complete import list is `wsock32`, `winmm`,
   `version`, `user32`, `oleaut32`, `ole32`, `msvcrt`, `msvcp60`, `msvcirt`,
   `mfc42`, `imgman31`, `gdi32`, `dsound`, `comdlg32`, `comctl32`, `advapi32`.
   All of those are present on Windows 11 as WOW64 32-bit DLLs except
   `imgman31.dll`, which ships in the application directory.
2. **It links `WSOCK32.dll`** — WinSock 1.x. That is exactly the DLL
   [IPXWrapper](https://github.com/solemnwarning/ipxwrapper) replaces.
   IPXWrapper does not substitute `ws2_32.dll`, so an application using the
   WinSock 2 IPX provider would not be intercepted. Landmark does not.

### The frame format matters

PHAST does not use Ethernet II. Captured MCU traffic is **IEEE 802.3 with an
802.2 LLC header** — DSAP `0xE0`, SSAP `0xE0`, control `0x03` (unnumbered
information) — carrying IPX with network number `0x00000000` and MCU
destination socket `0x1111`. This matches the daemon's own framing (see
`src/panja/ipx_socket.cpp` and `docs/architecture/architecture.md`).

Most IPX shims only handle Ethernet II with ethertype `0x8137`. IPXWrapper
originally did too; selectable LLC framing was added in 0.6.1 (2017) at the
request of a user whose industrial control equipment used precisely this
encapsulation. **Selecting the right frame type is the single most important
step below** — with the default Ethernet II setting, nothing works.

## Prerequisites

### 1. Npcap

Download the current installer from <https://npcap.com/> and run it elevated.

**There is no unattended install in the free edition.** Npcap's Users' Guide
documents `/S` as "available only with Npcap OEM", so the GUI installer is the
only option outside a commercial licence. There is also no Chocolatey package —
it was withdrawn from the community repository, consistent with Npcap's licence
forbidding redistribution. The vendor installer is the correct source.

Two installer options matter:

- **"Install Npcap in WinPcap API-compatible Mode"** — leave it **checked**
  (the default since 0.9985). IPXWrapper loads `wpcap.dll` and tests for it to
  decide whether real-IPX mode is available at all.
- **"Restrict Npcap driver's access to Administrators only"** — checked by
  default. Leave it checked and run the application elevated, or uncheck it to
  let an unelevated process capture. Elevation is usually needed anyway, so the
  default is the better choice.

An existing WinPcap installation does **not** need removing first. The guide
states of WinPcap-compatible mode: "This option also installs the DLLs to the
system directory, replacing WinPcap. Any existing WinPcap installation will be
removed." Removing it manually beforehand is harmless but unnecessary.

A quick way to confirm an old WinPcap is dead before you start: run
`tshark -D`. A warning that the NPF driver is not running means the capture
driver is installed but non-functional.

**Licence note:** the free edition covers up to five systems, with an unlimited
exemption only where Npcap is used solely with Nmap, Wireshark or Microsoft
Defender for Identity. Driving it from a third-party application such as
IPXWrapper falls outside that exemption and counts against the five.

### 2. IPXWrapper

Download the current IPXWrapper release and unpack it.
Releases: <https://github.com/solemnwarning/ipxwrapper/releases>

All of its DLLs are 32-bit i386, which is what a 32-bit target application
needs; there is no separate x64 set and none is wanted here.

Recent versions matter beyond currency. 0.8.0 replaced the old TCP-based SPX
emulation with real SPX on top of IPX, which works over real-IPX encapsulation
— earlier versions had no SPX at all in that mode. 0.8.1 fixed a crash when the
DLL is unloaded at runtime and a deadlock when an invalid socket is closed,
both of which matter for a process expected to stay up indefinitely.

Do not commit the archive or its DLLs here — `.gitignore` in this directory
excludes them.

## Setup

### Step 1 — place the DLLs

Copy the DLL files from the IPXWrapper archive into the directory containing
`Landmark.exe`. They must sit beside the executable, not in `System32`; the
loader finds them first and they shim that one application only. Nothing else
on the machine is affected, and removing them reverts everything.

### Step 2 — configure IPXWrapper

Run `ipxconfig.exe` (window title "IPXWrapper configuration") and set:

| Setting | Value |
|---|---|
| **Encapsulation type** | `Real IPX encapsulation (requires WinPcap)` |
| **Frame type** | `IEEE 802.2 (LLC)` |
| **Primary interface** | the adapter on the PHAST LAN — not `Default` |
| **Network number** | *(greyed out — see below)* |
| **Node number** | *(greyed out; the adapter MAC is used)* |

Under **Network adapters**, confirm `Enable interface` is checked for the
PHAST-facing adapter and unchecked for everything else — virtual switches,
Wi-Fi, loopback and VPN adapters included. Broadcast IPX on an unrelated
adapter wastes frames and makes captures harder to read.

**The network number cannot be set from the GUI in real-IPX mode, and its
default is wrong for PHAST.** Both per-interface fields are greyed out once
`Real IPX encapsulation` is selected, but the stored value is still used — and
IPXWrapper defaults to network `00:00:00:01` while PHAST uses `00:00:00:00`.
The mismatch breaks traffic in both directions: outbound frames are addressed
to a network no device is on, and inbound frames addressed to network `0` fail
the interface's filter and are discarded before the application sees them. The
application reports a working IPX socket and a live network, yet never
enumerates a device — while a capture shows frames flowing both ways. It is the
single most misleading failure mode in this whole procedure.

Fix it in the registry after configuring the GUI, replacing the MAC below with
the chosen adapter's:

```
reg export "HKCU\Software\IPXWrapper" ipxwrapper-backup.reg
reg add "HKCU\Software\IPXWrapper\AA:BB:CC:DD:EE:FF" /v net /t REG_BINARY /d 00000000 /f
reg add "HKCU\Software\IPXWrapper\00:00:00:00:00:00" /v net /t REG_BINARY /d 00000000 /f
```

The second line covers the wildcard entry, which is consulted in some paths.
Restart the application afterwards — IPXWrapper reads its configuration only at
process start. **Do not press OK or Apply in `ipxconfig` again afterwards**: with
the field greyed, saving can write the stale default back and silently undo
this.

Confirm the stored settings with `reg query "HKCU\Software\IPXWrapper" /s`.
A correct configuration shows `use_pcap=0x1`, `frame_type=0x3` (IEEE 802.2 LLC),
`primary` set to the chosen adapter's MAC, and `net=00000000` on that adapter.

The frame-type choices are `Ethernet II`, `Novell "raw" 802.3` and
`IEEE 802.2 (LLC)`. PHAST needs the third. The node number being derived from
the adapter MAC is correct and desirable: PHAST addresses clients by MAC, so
the host's own MAC becomes the IPX node, exactly as in a captured session.

Leave `Coalesce packets when saturated` off. For first-run diagnosis, the
`Enable logging` and `Log debugging messages (slow)` options are useful; turn
them off afterwards, and leave `Log WinSock API calls (even slower!)` off
unless chasing a specific failure.

### Step 3 — restore the database engine

This is the one genuinely fiddly part, and it is unrelated to IPX.

Landmark's installer self-registered **DAO 3.5 (`DAO350.DLL`)** and
**Jet 3.5 (`msjet35.dll`)**, and copied `Msacal70.ocx` (the 1996 Access
calendar control) and `PCDLIB32.DLL` into `System32`. There are no DAO imports
in the executable because MFC 4.2's `CDaoDatabase` loads DAO 3.5 dynamically by
CLSID — but the application's `.mdb` files go through it.

Jet 3.5 has not shipped with Windows since Windows 2000 and has no modern
redistributable. The practical source is an existing working 32-bit install:
copy the registered files off it.

From the donor machine's `System32` (i.e. `C:\Windows\System32` on a 32-bit
install) into the x64 host's **`C:\Windows\SysWOW64`** — copy whichever of
these exist:

```
msjet35.dll     msjint35.dll    msjter35.dll    mswdat10.dll
msrd2x35.dll    msexcl35.dll    msltus35.dll    mspdox35.dll
msxbse35.dll    mstext35.dll    msrepl35.dll    vbajet32.dll
expsrv.dll      Msacal70.ocx    PCDLIB32.DLL
```

Then copy `DAO350.DLL` into
`C:\Program Files (x86)\Common Files\microsoft shared\DAO\`.

Register the COM components using the **32-bit** `regsvr32`, from an elevated
shell:

```
C:\Windows\SysWOW64\regsvr32.exe C:\Windows\SysWOW64\msjet35.dll
C:\Windows\SysWOW64\regsvr32.exe "C:\Program Files (x86)\Common Files\microsoft shared\DAO\DAO350.DLL"
C:\Windows\SysWOW64\regsvr32.exe C:\Windows\SysWOW64\Msacal70.ocx
```

Self-registration writes to `HKLM\SOFTWARE\WOW6432Node\...` automatically,
which is what a 32-bit application reads — this is why the 32-bit `regsvr32`
matters. Using `C:\Windows\System32\regsvr32.exe` writes the 64-bit view and
the application will not see it.

If self-registration does not produce a working engine, export
`HKLM\SOFTWARE\Microsoft\Jet\3.5` (including its `Engines` subkeys) from the
donor machine, edit the paths in the `.reg` file to `WOW6432Node`, and import
it.

> This step is the least certain in the whole procedure. Jet 3.5 is 1997
> software and its behaviour on Windows 11 is not something this document can
> promise. Keep the working 32-bit installation available until Landmark has
> opened its project and completed a write to real hardware.

### Step 4 — application compatibility

Right-click `Landmark.exe` → Properties → Compatibility:

- **Run this program as an administrator** — required for packet-capture access
  unless Npcap was installed with `/admin_only=no`.
- Compatibility mode `Windows XP (Service Pack 3)` if the UI misbehaves.
  Try without it first; it is not needed for networking.

If the application is installed under `C:\Program Files`, elevation is not
optional. UAC file virtualisation silently redirects its writes to
`%LOCALAPPDATA%\VirtualStore\Program Files (x86)\<app>\`, and once a
redirected copy of a database exists, **an unelevated run reads that copy while
an elevated run reads the real file**. Both load without error, so the split is
invisible until edits go missing. If it has already happened, the two files
will have diverged — though note that Jet rewrites header state on every open,
so differing checksums alone do not prove lost edits. Settle on the real path
as authoritative, remove the virtualised copy, and pin the shortcut to "Run as
administrator" so it cannot recur.

Note that `Landmark.hlp` will not open — WinHlp32 was removed after Windows 8.
The PDF manual shipped alongside it is the replacement.

## Running Landmark as a live controller

If Landmark is not merely a programming tool but the thing that executes macros
and automations, its availability *is* the automation system's availability, and
the registration heartbeat described under Troubleshooting becomes the binding
constraint. Treat the machine as an appliance:

- **Never let it sleep, hibernate or blank into power saving.** Set the power
  plan to never sleep and never turn off the disk; disable USB selective
  suspend. On a laptop, also set the lid-close action to do nothing.
- **Control reboots.** Configure Windows Update active hours or deferral so the
  host does not restart unattended, and set auto-login plus a startup shortcut
  so Landmark comes back by itself after any restart that does happen.
- **Do not snapshot or back up a running guest** if a VM is used. Checkpoint
  creation and most backup integrations briefly stun the VM, which is long
  enough to be evicted from every MCU client table.
- **Give it deterministic resources** if a VM is used: disable Dynamic Memory,
  avoid host CPU oversubscription, and set the automatic start action so the
  guest returns after a host reboot.
- **If the current controller is a guest on the machine you are migrating to,
  there is no uptime tradeoff to weigh.** A guest's availability is a strict
  subset of its host's: anything that stops the host already stops the guest.
  Moving the controller from guest to host can only improve availability, while
  also removing guest scheduling jitter. Weigh a dedicated machine only when
  the alternative host is *not* already running continuously.
- **Watch for the failure directly.** A capture filtered on `llc && ipx` should
  show the controller's `CLIENT_PRESENT` at a steady ~1 Hz. Gaps in that
  cadence are the fault, and they are visible long before anyone notices a
  macro misbehaving.

This is a stopgap posture. Every one of these constraints exists because a
desktop application is holding a real-time registration, which is the thing a
resident daemon is for.

## On a Hyper-V host: which adapter to use

If the machine is a Hyper-V host and its physical NIC is bound to an external
virtual switch, the host does not send through the physical adapter directly —
it sends through a `vEthernet (<switch name>)` virtual adapter, and the
physical adapter carries the switch's aggregate traffic. Check with
`netsh interface show interface`; a `vEthernet (...)` entry means this applies.

The two adapters serve different purposes here, and picking the wrong one for
each job wastes a lot of time:

| Purpose | Adapter |
|---|---|
| IPXWrapper `Primary interface` | the **`vEthernet (<switch name>)`** adapter — the host's own path onto the segment |
| Capturing **only** host traffic | the same `vEthernet (...)` adapter |
| Capturing host **and** guest traffic together | the **physical** adapter, which sees everything crossing the switch |

That last row is useful: while comparing a host-native instance against one
still running in a guest, a single capture on the physical adapter shows both
clients' frames side by side, distinguishable by source MAC.

Under **Network adapters** in `ipxconfig`, enable only the `vEthernet (...)`
adapter. Leaving the physical adapter and other virtual switches enabled sends
duplicate broadcasts and makes captures much harder to read.

## Migrating by running side-by-side

Because MCUs key their client table on `(MAC, src_socket)` and support several
clients at once, a host-native instance can be brought up while the existing
one keeps running — which is the safest way to prove the new path before
committing to it. Two cautions make the difference between a useful comparison
and a confusing one:

- **Give the new instance its own copy of the project directory.** The project
  lives in Jet `.mdb` files. Two instances opening one copy — over a share or a
  bind mount — contend on Jet's locking file and risk corrupting the project.
  Copy the whole application directory to the new host and work from that.
  **Do not place it under `C:\Program Files`**: the application writes its
  `.mdb` files inside its own directory, and Jet needs write access to create
  its lock file there. A protected location triggers UAC file virtualisation or
  outright permission errors. A plain path such as `C:\Landmark` avoids both.
- **Only one instance should hold the controller role at a time.** Validating
  enumeration and the network log in parallel is safe and read-mostly. But if
  both instances are live controllers, both will execute the same macros and
  automations: absolute commands (set a level, recall a preset) are mostly
  harmless when duplicated, while toggles, sequences and anything stateful are
  not — and duplicate execution produces symptoms that look exactly like the
  intermittent faults being diagnosed.

A workable order:

1. Bring the new instance up with the old one still running. Confirm it
   enumerates devices and its network log populates. Capture on the physical
   adapter and verify both clients appear with distinct source MACs and that
   each receives `MCU_PRESENT` replies to its own MAC.
2. Compare the two network logs over the same window. Gaps or retransmissions
   present in one and absent in the other are the measurement worth having.
3. Cut over: stop the old instance, confirm the new one's `CLIENT_PRESENT`
   holds a steady ~1 Hz, and exercise the macros that were misbehaving.
4. Keep the old instance shut down but intact until a write to real hardware
   has succeeded from the new one.

## Rebuilding on a new host

The full sequence, in order. Only the first two steps are interactive.

1. **Install Npcap** from <https://npcap.com> using the GUI installer, leaving
   WinPcap API compatibility enabled. There is no Chocolatey package (the
   licence forbids redistribution) and `/S` is OEM-licensed, so this cannot be
   scripted. An existing WinPcap installation is removed by the installer.
2. **Install Landmark** with its own setup executable. On the host documented
   here it self-registered Jet 3.5 and DAO 3.5 successfully, so no separate
   database runtime was needed and
   [Step 3](#step-3--restore-the-database-engine) could be skipped entirely.
   Confirm that by opening a project: if it loads, the database engine is fine.
   Step 3 is the fallback for when that self-registration does not take on a
   64-bit host.
3. **Run `ipxconfig.exe` once** and select real IPX mode with frame type
   IEEE 802.2 (LLC), so it enumerates the host's adapters into the registry.
4. **Run `Install-LandmarkIpx.ps1`** to apply the rest:

   ```powershell
   # inspect without changing anything
   .\Install-LandmarkIpx.ps1 -CheckOnly

   # apply (needs elevation to write into Program Files)
   gsudo powershell -File .\Install-LandmarkIpx.ps1 `
       -IpxWrapperDir C:\staging\ipxwrapper-0.8.1 `
       -ProjectSource C:\staging\project.zip -ProjectName <ProjectName>
   ```

   Note the trade-off on location. `-LandmarkDir` defaults to the standard
   `Program Files (x86)` install path, which is where Landmark's own installer
   puts it, and the script's forced elevation is what makes a Jet project
   usable there. Installing outside `Program Files` (see
   [Migrating by running side-by-side](#migrating-by-running-side-by-side))
   avoids UAC file virtualisation altogether and is the safer choice for a new
   host; pass `-LandmarkDir` to match wherever Landmark was actually installed.

   It stages the IPXWrapper files, sets `use_pcap` and `frame_type`, forces the
   **IPX network number to 0 on every adapter key** plus the wildcard, marks
   `Landmark.exe` to always run elevated, reports any VirtualStore fork, and
   optionally restores the project folder. Every step is idempotent, so
   re-running it is also the way to audit a host.

5. **Start Landmark and confirm the device list populates**, then verify on the
   wire as described under [Verification](#verification).
6. **Power-cycle the MCU, leaving Landmark running.** Devices announce
   themselves as they come back up, and Landmark has to be listening to record
   them. They do so on their own schedule, so the list fills in gradually rather
   than all at once, and it is not steady for about twenty minutes --
   see [Stale MCU enumeration](#stale-mcu-enumeration-looks-like-healthy-hardware),
   which also explains why this step is the easiest in the sequence to skip.
7. **Back up the project folder.** Landmark's own `Project Backup` folder
   rotates, so it is not a substitute for a copy kept elsewhere.

### Device bindings are not part of a rebuild

Attachments between project objects and hardware live in the project's `.ppj`
file as the devices' unique neuron IDs. They travel with the project folder, so
a rebuild does **not** require re-identifying devices.

This is worth stating because it is easy to conclude the opposite. A migration
performed here surfaced a large number of unattached devices immediately after
the move, which looked like the copy having lost them. It had not: every
archived copy of that project, including each generation in Landmark's own
`Project Backup` folder, contained exactly the same incomplete set. The
bindings had been missing long before the host changed, and reattaching them
was a one-time repair rather than a migration step.

Two things follow. A rebuild from a *current* project folder comes up fully
attached. And after any repair work, the live project is the only complete
copy -- back it up before anything else, because the archive it came from is by
definition the degraded one.

A capture of the bus is an independent record of the bindings: every device
announces its neuron ID periodically, so the set of `(subnet, node) -> neuron
ID` observed on the wire can be compared against what the project holds. That
comparison is what distinguishes a genuinely unattached object from one bound
to hardware that has since been replaced -- and it catches transcription errors
in any hand-maintained inventory.

### Stale MCU enumeration looks like healthy hardware

The MCU holds the enumeration of what is on the bus, and Landmark works from
that. A device the MCU has not enumerated is invisible to Landmark even when the
device itself is working perfectly: Landmark discards its keypad events and
macros skip it.

None of this presents as a communication fault, which is what makes it expensive
to diagnose:

- the keypad's own display reports that it has found the master and that the
  wire is good -- both true;
- it shows no menu at all, because Landmark is what serves menus and Landmark is
  not answering;
- the object sits greyed, or detached, in the Network view's assignment tab;
- direct load control keeps working, so the bus is plainly fine.

A capture settles it in one pass, and the cleanest form of that test is to press
buttons on an affected keypad and on a working one inside the same window. The
affected keypad's press and release events arrive at the PC correctly formed,
carrying their button bitmasks, and draw no reply whatsoever; the keypad that
has announced draws a reply for substantially every event. The keypads are not
failing to ask. Landmark is declining to answer.

Power-cycling the MCU forces a full re-enumeration and clears it: every device
announces within a short burst, and Landmark begins answering immediately.

Two consequences are worth carrying away. After a migration, do this before
concluding anything about missing or unattached devices -- objects bound to
hardware that had merely gone unenumerated come back at the same time, so they
are indistinguishable beforehand from objects bound to hardware that is really
gone. And treat any device inventory gathered while enumeration was stale as a
lower bound rather than a record, the hand-maintained kind included.

**Allow about twenty minutes before judging the result.** Attachment is unstable
while the system settles: devices come up, some drop out again, and more than one
scan may pass before the list holds steady. Reading the screen during that window
is how a successful power cycle gets mistaken for a failed one, and how a
settling artefact gets mistaken for an ongoing decay cycle. Both are easy to
misjudge from a single window; wait for the list to stop moving before drawing
any conclusion from it.

### Reading the assignment tab: transient grey is normal

Landmark marks a device detached after roughly 300 seconds without an
announcement. Devices announce about every 220 seconds, but with enough spread
that gaps can cross that line, so **grey on its own means nothing**. A device
greys, announces, and comes straight back.

What matters is grey that *persists* across several announcement cycles. That is
a fault; anything shorter is the system working normally.

Keypads are not a special class, which is the easiest way to misread this. They
run the same ~220 second schedule as loads; what differs is the length of the
tail, and that varies with the state of the bus. Where it is long, several
keypads skip the same round, so they grey together and return together, which
looks like a separate cycle and is not one.

A device missing most of its announcements is worth investigating, and so are
long multi-cycle gaps -- but investigate the bus before the device. On the
installation documented here two units sat at 85% and 41% missed announcements
against a system baseline near 12%, one of them with a 661-second gap, and they
read unambiguously as failing hardware. They were not: both later returned to
normal rates with nobody having touched them, one of them to zero missed
announcements across an hour. A unit electrically worst-placed on a marginal bus
presents exactly as a dying unit, and a per-device rate cannot tell the two
apart.

A device that never announces at all, across a window of several cycles, is a
different and simpler case: absent or dead.

Treat any baseline rate with care. If it is derived by comparing observed counts
against a strict cadence, normal jitter inflates it, so a system-wide figure of
that kind is softer than a per-device outlier standing well clear of it.

**What is not yet understood.** Episodes still recur on this installation in
which many devices grey at once and then recover on their own, and for as long
as a keypad stays grey it has also been unresponsive to its own key presses --
the grey is a real loss of communication, not a bookkeeping artefact in
Landmark. Episodes have recurred after both an MCU power cycle and the
termination of an unterminated card frame, each of which measurably improved the
announcement statistics for as long as they were observed. So neither is the
whole story, and a figure measured in one quiet hour is not a baseline for this
system. Until the cause is known, read a mass greying that clears by itself as
unexplained -- not as a fault you have fixed, and not as normal behaviour.

## Verification

Work in this order; each step isolates a different layer.

1. **Frames leave the host.** With Landmark running and attempting to contact
   the bus, capture on the PHAST adapter in Wireshark. Filter on `llc && ipx`.
   Expect frames whose source MAC is the host adapter, destination
   `ff:ff:ff:ff:ff:ff`, LLC DSAP and SSAP `0xE0`, control `0x03`, IPX
   destination socket `0x1111`. If Wireshark decodes them as Ethernet II, or
   the ethertype field shows `0x8137`, the frame type is set wrong — return to
   Step 2.
2. **The MCUs answer.** Look for unicast replies to the host MAC in the same
   capture. Frames out but nothing back usually means the adapter is on the
   wrong VLAN or segment, not a shim problem.
3. **Landmark sees devices.** Its network log should populate and device
   discovery should enumerate the bus.

## Troubleshooting

### Intermittent behaviour: slow responses, partially applied macros

Symptoms like sluggish menu response, macros affecting the wrong number of
devices, or automations running inconsistently are usually **bus-level**, not
application-level. Check, in order:

- **Missed registration heartbeats.** This is the first thing to check when
  Landmark is used as a live controller. A client stays registered with each
  MCU by repeating its `CLIENT_PRESENT` broadcast — and Landmark does this
  roughly **once per second** in practice, far more often than the 16 s the
  protocol allows. MCU client-table entries are TTL-evicted once those stop
  arriving. A stall of a second or two is therefore enough to be dropped by the
  MCUs, after which macros and automations silently stop until re-registration
  completes. Intermittent, partially-applied macro behaviour is the expected
  symptom. Anything that pauses the process — guest scheduler latency, host
  CPU contention, dynamic-memory ballooning, a checkpoint or backup that stuns
  a VM, power management, or a time resynchronisation jump — produces it. See
  `docs/architecture/driver-analysis.md` → *MCU Client Registration Model*.
- **More than one PHAST client on the wire.** Usually *not* a fault: MCUs key
  their client table on `(MAC, src_socket)` and support several clients at
  once, each receiving its own independent `kLink` stream, so Landmark and
  `panja-bridge` are expected to coexist. The table limit is undocumented
  though, so on a bus with many registered clients it is worth confirming by
  capture — look for `MCU_PRESENT` replies addressed to each client's MAC.
- **Device- or bus-level faults.** If a capture shows Landmark's commands going
  out cleanly and being acknowledged, the inconsistency is downstream of IPX
  entirely — failing MCU-to-device links, a marginal supply on a dimmer rail,
  or an MCU timing out on part of a macro's device list. A macro affecting the
  wrong *number* of devices is the signature to look for here, since the
  command itself transmitted correctly.
- **NIC offload mangling non-IP frames.** 802.3 frames carry a length field
  where Ethernet II carries an ethertype. Some drivers and some virtual
  switches handle them poorly under load. If frames are being dropped,
  disabling large-send and checksum offload on the adapter is worth testing.

### Nothing is transmitted at all

- `Real IPX encapsulation` greyed out, or "WinPcap not found" — `wpcap.dll` is
  missing. Npcap was installed without WinPcap-compatible mode.
- Frames absent from the capture but Landmark reports no error — Npcap's
  Administrators-only restriction is in effect and Landmark is not elevated.
- Check that the intended adapter is the `Primary interface` and that it has
  `Enable interface` checked.

## Known limitations

- **NetBIOS over IPX is not emulated.** IPXWrapper provides IPX and SPX only.
  If any Landmark function depends on NetBIOS-over-IPX it will not work, and a
  32-bit Windows installation remains the only option for that function.
- **SPX in real-IPX mode is new.** It arrived in 0.8.0. If project or firmware
  uploads use SPX rather than plain IPX datagrams, treat them as the highest
  risk operation and test against hardware you can recover.
- Real-IPX mode needs a packet-capture driver and therefore a physical or
  bridged adapter on the same layer-2 segment as the MCUs. It cannot route.

## References

- IPXWrapper: <https://github.com/solemnwarning/ipxwrapper>
- LLC framing support (issue #1, closed in 0.6.1):
  <https://github.com/solemnwarning/ipxwrapper/issues/1>
- Npcap: <https://npcap.com/>
- Microsoft, on NWLink's absence from 64-bit Windows:
  <https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-server-2003/cc786543(v=ws.10)>
- PHAST framing and protocol constants: `docs/architecture/architecture.md`,
  `src/panja/ipx_socket.cpp`
