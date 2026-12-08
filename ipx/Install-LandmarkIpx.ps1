<#
.SYNOPSIS
    Configures a 64-bit Windows host to run PHAST Landmark over IPX.

.DESCRIPTION
    64-bit Windows has no IPX transport -- NWLink was never ported -- so Landmark
    reaches the PHAST bus through IPXWrapper's WinSock 1.x shim over Npcap. This
    script performs the configuration steps between "installers finished" and
    "Landmark talks to the MCU". Every step is idempotent and reports its own
    result, so it is safe to re-run.

    It deliberately does NOT install Npcap or Landmark. Npcap's silent switch is
    OEM-licensed and it has no Chocolatey package; Landmark ships a legacy
    interactive installer. Both are reported as prerequisites instead.

    Writing into Program Files requires elevation. Run via:
        gsudo powershell -File .\Install-LandmarkIpx.ps1 -IpxWrapperDir <dir>

    Elevate as the SAME account that runs Landmark. The IPX settings, the
    elevation layer and the VirtualStore check all live in per-user state
    (HKCU and %LOCALAPPDATA%); elevating with separate admin credentials
    writes them into the administrator's profile instead, where Landmark will
    never read them -- and every step still reports OK.

.PARAMETER LandmarkDir
    Landmark install directory. Defaults to the 32-bit Program Files location.

.PARAMETER IpxWrapperDir
    Directory holding an extracted IPXWrapper release. Required unless
    -CheckOnly is passed.

.PARAMETER ProjectSource
    Optional .zip or folder to restore into <LandmarkDir>\Projects\<ProjectName>.

.PARAMETER ProjectName
    Project folder name to restore as. Required with -ProjectSource.

.PARAMETER CheckOnly
    Report state and change nothing.

.EXAMPLE
    .\Install-LandmarkIpx.ps1 -CheckOnly

.EXAMPLE
    gsudo powershell -File .\Install-LandmarkIpx.ps1 -IpxWrapperDir C:\staging\ipxwrapper-0.8.1
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [string] $LandmarkDir = (Join-Path ${env:ProgramFiles(x86)} 'Landmark'),
    [string] $IpxWrapperDir,
    [string] $ProjectSource,
    [string] $ProjectName,
    [switch] $CheckOnly
)

$ErrorActionPreference = 'Stop'
$script:Fail = 0

if (-not $CheckOnly -and -not $IpxWrapperDir) {
    throw 'Pass -IpxWrapperDir (the extracted IPXWrapper release), or -CheckOnly to audit without changing anything.'
}

function Report {
    param([ValidateSet('OK','FIXED','SKIP','WARN','FAIL')][string]$State, [string]$Message)
    $colour = @{ OK='Green'; FIXED='Cyan'; SKIP='DarkGray'; WARN='Yellow'; FAIL='Red' }[$State]
    Write-Host ('  [{0,-5}] {1}' -f $State, $Message) -ForegroundColor $colour
    if ($State -eq 'FAIL') { $script:Fail++ }
}

function Test-Elevated {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    (New-Object Security.Principal.WindowsPrincipal $id).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

# --- 1. Prerequisites -------------------------------------------------------
Write-Host "`nPrerequisites" -ForegroundColor White

# Npcap always installs its own DLLs under System32\Npcap, whether or not
# WinPcap API-compatible mode was selected, so that path proves nothing. The
# shim needs the compatibility DLLs, and because Landmark is 32-bit it needs the
# SysWOW64 copy specifically.
$npcapDriver = Get-Service npcap -ErrorAction SilentlyContinue
$compatDll   = Join-Path $env:SystemRoot 'SysWOW64\wpcap.dll'
if (-not $npcapDriver) {
    Report FAIL 'Npcap NOT installed. Install from https://npcap.com (GUI installer). No Chocolatey package exists and /S is OEM-only.'
} elseif (-not (Test-Path $compatDll)) {
    Report FAIL "Npcap is installed but WinPcap API-compatible mode is not: $compatDll is missing. Re-run the Npcap installer with 'Install Npcap in WinPcap API-compatible Mode' checked, or IPXWrapper cannot select real IPX mode."
} else {
    Report OK 'Npcap present with WinPcap API compatibility (32-bit shim available)'
}

$landmarkExe = Join-Path $LandmarkDir 'Landmark.exe'
if (Test-Path $landmarkExe) {
    Report OK "Landmark found at $LandmarkDir"
} else {
    Report FAIL "Landmark.exe not found under $LandmarkDir. Run its setup executable first, then re-run this script."
}

if ($script:Fail) { Write-Host "`nPrerequisites missing -- stopping.`n" -ForegroundColor Red; exit 1 }

# --- 2. IPXWrapper files ----------------------------------------------------
# dpwsockx.dll and dplay-setup.exe are DirectPlay only; Landmark does not use them.
Write-Host "`nIPXWrapper files" -ForegroundColor White
$needed = 'wsock32.dll','ipxwrapper.dll','mswsock.dll','ipxconfig.exe'

if ($CheckOnly) {   # -IpxWrapperDir is guaranteed otherwise by the throw above
    foreach ($f in $needed) {
        if (Test-Path (Join-Path $LandmarkDir $f)) { Report OK $f } else { Report WARN "$f missing (pass -IpxWrapperDir to stage it)" }
    }
} else {
    if (-not (Test-Elevated)) {
        Report FAIL "Not elevated -- cannot write to $LandmarkDir. Re-run with: gsudo powershell -File .\Install-LandmarkIpx.ps1 ..."
        exit 1
    }
    foreach ($f in $needed) {
        $src = Join-Path $IpxWrapperDir $f
        $dst = Join-Path $LandmarkDir $f
        if (-not (Test-Path $src)) { Report FAIL "$f not found in $IpxWrapperDir"; continue }
        if ((Test-Path $dst) -and (Get-FileHash $src).Hash -eq (Get-FileHash $dst).Hash) {
            Report OK "$f already current"
        } elseif ($PSCmdlet.ShouldProcess($dst, 'Copy IPXWrapper file')) {
            Copy-Item $src $dst -Force
            Report FIXED "$f staged"
        }
    }
}

# --- 3. IPX settings --------------------------------------------------------
# frame_type 3 = IEEE 802.2 (LLC). PHAST uses IEEE 802.3 + 802.2 LLC framing,
# never Ethernet II (0x8137).
Write-Host "`nIPX settings" -ForegroundColor White
$root = 'HKCU:\Software\IPXWrapper'

if (-not (Test-Path $root)) {
    if ($CheckOnly) {
        Report WARN 'No IPXWrapper configuration yet -- run ipxconfig.exe once, then re-run.'
    } elseif ($PSCmdlet.ShouldProcess($root, 'Create key')) {
        New-Item $root -Force | Out-Null; Report FIXED 'created configuration key'
    }
}

if (Test-Path $root) {
    foreach ($kv in @{ use_pcap = 1; frame_type = 3 }.GetEnumerator()) {
        $cur = (Get-ItemProperty $root -Name $kv.Key -ErrorAction SilentlyContinue).($kv.Key)
        if ($cur -eq $kv.Value) {
            Report OK "$($kv.Key) = $($kv.Value)"
        } elseif ($CheckOnly) {
            Report WARN "$($kv.Key) = $cur (expected $($kv.Value))"
        } elseif ($PSCmdlet.ShouldProcess("$root\$($kv.Key)", "Set to $($kv.Value)")) {
            Set-ItemProperty $root -Name $kv.Key -Value $kv.Value -Type DWord
            Report FIXED "$($kv.Key) set to $($kv.Value)"
        }
    }

    # --- The decisive setting -------------------------------------------------
    # IPXWrapper defaults each adapter's IPX network number to 1; PHAST requires
    # 0. The field is greyed out in ipxconfig when real-IPX mode is selected, so
    # the registry is the only way to set it. A wrong value here presents as
    # "socket opens, network looks live, no devices found" -- it breaks both
    # directions silently. Every adapter key is corrected, not just the one in
    # use, plus the 00:00:00:00:00:00 wildcard, so the setting survives the host
    # binding to a different NIC later.
    Write-Host "`nIPX network number (must be 0 for PHAST)" -ForegroundColor White
    $zero = [byte[]](0,0,0,0)
    $keys = @(Get-ChildItem $root -ErrorAction SilentlyContinue | Select-Object -ExpandProperty PSChildName)
    if (-not $keys) {
        Report FAIL 'no adapter keys -- run ipxconfig.exe once so it enumerates the NICs. Only the wildcard can be corrected until then, so this audit is not conclusive.'
    }
    # The wildcard key applies to any adapter without one of its own, so it is
    # always corrected even when no adapter keys exist yet.
    $wildcard = '00:00:00:00:00:00'
    if ($keys -notcontains $wildcard) { $keys += $wildcard }

    foreach ($k in $keys) {
        $path = Join-Path $root $k
        $cur  = (Get-ItemProperty $path -Name net -ErrorAction SilentlyContinue).net
        $hex  = if ($cur) { ($cur | ForEach-Object { $_.ToString('x2') }) -join '' } else { '(unset)' }
        if ($cur -and -not (Compare-Object $cur $zero)) {
            Report OK "$k  net = 00000000"
        } elseif ($CheckOnly) {
            Report WARN "$k  net = $hex  -- WRONG, PHAST needs 00000000"
        } elseif ($PSCmdlet.ShouldProcess($path, 'Set IPX network number to 0')) {
            if (-not (Test-Path $path)) { New-Item $path -Force | Out-Null }
            Set-ItemProperty $path -Name net -Value $zero -Type Binary
            Report FIXED "$k  net $hex -> 00000000"
        }
    }
}

# --- 4. Always run elevated -------------------------------------------------
# Unelevated, Landmark's writes into Program Files are redirected by UAC into
# %LOCALAPPDATA%\VirtualStore. Once a redirected copy exists, unelevated reads
# come from it and elevated reads come from the real path: the project silently
# forks in two, and edits land in whichever copy that session happened to open.
Write-Host "`nElevation" -ForegroundColor White
$layers = 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers'
$cur = (Get-ItemProperty $layers -Name $landmarkExe -ErrorAction SilentlyContinue).$landmarkExe
if ($cur -and ($cur -split '\s+') -contains 'RUNASADMIN') {
    Report OK "Landmark.exe set to always run as administrator (layers: $cur)"
} elseif ($CheckOnly) {
    # Two independent mechanisms grant elevation, and this only sees one. A
    # shortcut with "Run as administrator" ticked stores that flag in the .lnk,
    # so launching through it elevates even with no layer set here. Launching
    # the executable directly then does NOT, and that path forks the project.
    Report WARN 'No RUNASADMIN layer on Landmark.exe. If you launch via a shortcut with "Run as administrator" ticked, that path is covered -- but running Landmark.exe directly will not elevate, and its writes will fork into VirtualStore. Setting the layer covers both.'
} elseif ($PSCmdlet.ShouldProcess($landmarkExe, 'Always run as administrator')) {
    if (-not (Test-Path $layers)) { New-Item $layers -Force | Out-Null }
    # The value is a token list, and a compatibility mode such as WINXPSP3 may
    # already be set (the runbook suggests one). Append rather than replace, or
    # the shim is silently dropped.
    $tokens = @()
    if ($cur) { $tokens = @($cur -split '\s+' | Where-Object { $_ -and $_ -ne '~' }) }
    if ($tokens -notcontains 'RUNASADMIN') { $tokens += 'RUNASADMIN' }
    $value = '~ ' + ($tokens -join ' ')
    Set-ItemProperty $layers -Name $landmarkExe -Value $value
    Report FIXED "Landmark.exe layers set to '$value'"
}

# --- 5. VirtualStore fork ---------------------------------------------------
# Reported, never deleted automatically: if Landmark has been run unelevated the
# redirected copy may hold the most recent edits, and removing it would discard
# them. The operator decides which copy is authoritative.
Write-Host "`nVirtualStore" -ForegroundColor White
$vs = Join-Path $env:LOCALAPPDATA ('VirtualStore\' + $LandmarkDir.Substring(3))
if (-not (Test-Path $vs)) {
    Report OK 'no redirected copy'
} else {
    Report WARN "redirected copy exists: $vs"
    $a = Get-ChildItem $vs -Recurse -Filter *.ppj -ErrorAction SilentlyContinue |
         Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $b = Get-ChildItem (Join-Path $LandmarkDir 'Projects') -Recurse -Filter *.ppj -ErrorAction SilentlyContinue |
         Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($a) { Report WARN ("  newest project in VirtualStore : {0:yyyy-MM-dd HH:mm}  {1}" -f $a.LastWriteTime, $a.Name) }
    if ($b) { Report WARN ("  newest project in real path    : {0:yyyy-MM-dd HH:mm}  {1}" -f $b.LastWriteTime, $b.Name) }
    Report WARN '  Compare the two, keep the one you want, then delete the VirtualStore copy by hand.'
}

# --- 6. Project restore -----------------------------------------------------
if ($ProjectSource) {
    Write-Host "`nProject restore" -ForegroundColor White
    if (-not $ProjectName) {
        Report FAIL '-ProjectName is required with -ProjectSource'
    } else {
        $dest = Join-Path $LandmarkDir "Projects\$ProjectName"
        if (Test-Path $dest) {
            Report WARN "$dest already exists -- not overwritten. Move it aside first."
        } elseif ($CheckOnly) {
            Report SKIP "would restore $ProjectSource -> $dest"
        } elseif ($PSCmdlet.ShouldProcess($dest, 'Restore project')) {
            New-Item $dest -ItemType Directory -Force | Out-Null
            if ($ProjectSource -match '\.zip$') { Expand-Archive $ProjectSource $dest -Force }
            else { Copy-Item (Join-Path $ProjectSource '*') $dest -Recurse -Force }
            $n = (Get-ChildItem $dest -Recurse -Filter *.ppj).Count
            Report FIXED "restored to $dest ($n .ppj file(s))"
        }
    }
}

# --- Summary ----------------------------------------------------------------
Write-Host "`nRemaining manual steps" -ForegroundColor White
if ($CheckOnly) { Write-Host '  (-CheckOnly: nothing above was changed)' -ForegroundColor DarkGray }
Write-Host @'
  1. Start Landmark -- elevated, via the RUNASADMIN layer or a shortcut set to
     run as administrator -- and open the project.
  2. Confirm the device list populates. "Socket opens but no devices" almost
     always means an IPX network number of 1 somewhere -- re-run with
     -CheckOnly to confirm every adapter key reads 00000000.
  3. Verify traffic on the wire before trusting it, e.g.
       tshark -i <iface> -Y "llc && ipx" -c 20
     CLIENT_PRESENT broadcasts should appear roughly once a second. A bare
     "llc" capture filter also matches STP and other LLC traffic, so filter on
     ipx rather than trusting frame counts alone.
  4. Back up the project folder once it loads correctly. Landmark's own
     Project Backup folder rotates and is not a substitute.
'@ -ForegroundColor Gray

if ($script:Fail) { Write-Host "$($script:Fail) check(s) failed.`n" -ForegroundColor Red; exit 1 }
Write-Host "Done.`n" -ForegroundColor Green
