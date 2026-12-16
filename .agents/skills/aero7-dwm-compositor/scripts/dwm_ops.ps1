<#
.SYNOPSIS
  Credential-free Windows PowerShell 5.1 remote build, test, nested preview, and bare-metal KMS
  capture helper for aero7-dwm (Smithay/Rust) on AlmaLinux 10.3 + NVIDIA GTX 750 Ti.
  Reads host/credentials strictly from gitignored deploy.local.json (or AERO7_* env vars).
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-dwm-compositor/scripts/dwm_ops.ps1 -Action status
  powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-dwm-compositor/scripts/dwm_ops.ps1 -Action build
  powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-dwm-compositor/scripts/dwm_ops.ps1 -Action test
  powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-dwm-compositor/scripts/dwm_ops.ps1 -Action nested -ExitAfterMs 6000 -OutPath build/captures/dwm_nested.png
  powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-dwm-compositor/scripts/dwm_ops.ps1 -Action kms-test -ExitAfterMs 7000 -OutPath build/captures/dwm_kms.png
  powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-dwm-compositor/scripts/dwm_ops.ps1 -Action install-session
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("status", "sync", "build", "test", "nested", "kms-test", "install-session", "logs")]
    [string]$Action,

    [string]$RemoteBuildDir = "",
    [switch]$SkipSync,
    [switch]$SkipBuild,
    [switch]$DebugBuild,

    [int]$Width = 1920,
    [int]$Height = 1080,
    [int]$ExitAfterMs = 6500,
    [int]$CaptureDelayMs = 3500,
    [int]$Vt = 3,
    [int]$ReturnVt = 2,
    [string[]]$SpawnCmds = @(),
    [string]$ExtraArgs = "",
    [string]$OutPath = "",
    [int]$Lines = 60
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")).Path
$LocalDwmDir = Join-Path $RepoRoot "aero7-dwm"

function Resolve-OpenSshExecutable {
    param([string]$Configured, [string]$CommandName, [string[]]$CandidatePaths)
    if ($Configured -and (Test-Path -LiteralPath $Configured)) { return $Configured }
    $cmd = Get-Command $CommandName -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -and (Test-Path -LiteralPath $cmd.Source)) { return $cmd.Source }
    foreach ($cand in $CandidatePaths) {
        if ($cand -and (Test-Path -LiteralPath $cand)) { return $cand }
    }
    return $Configured
}

function Load-DeployConfig {
    $cfg = [ordered]@{
        host         = $env:AERO7_HOST
        ssh_user     = $env:AERO7_SSH_USER
        ssh_password = $env:AERO7_SSH_PASS
        desktop_user = $env:AERO7_DESKTOP_USER
        desktop_uid  = $env:AERO7_DESKTOP_UID
        ssh_exe      = $env:AERO7_SSH_EXE
        scp_exe      = $env:AERO7_SCP_EXE
    }

    $localJson = Join-Path $RepoRoot "deploy.local.json"
    if (Test-Path -LiteralPath $localJson) {
        $j = Get-Content -Raw -Encoding UTF8 $localJson | ConvertFrom-Json
        foreach ($k in @("host", "ssh_user", "ssh_password", "desktop_user", "desktop_uid", "ssh_exe", "scp_exe")) {
            if (-not $cfg[$k] -and $j.PSObject.Properties.Name -contains $k) {
                $cfg[$k] = [string]$j.$k
            }
        }
    }

    if (-not $cfg.ssh_user) { $cfg.ssh_user = "root" }
    if (-not $cfg.desktop_user) { $cfg.desktop_user = "d" }
    if (-not $cfg.desktop_uid) { $cfg.desktop_uid = "1000" }
    $cfg.ssh_exe = Resolve-OpenSshExecutable -Configured $cfg.ssh_exe -CommandName "ssh" -CandidatePaths @(
        "C:\Program Files\Git\usr\bin\ssh.exe",
        "D:\Program Files\Git\usr\bin\ssh.exe",
        (Join-Path $env:SystemRoot "System32\OpenSSH\ssh.exe")
    )
    $cfg.scp_exe = Resolve-OpenSshExecutable -Configured $cfg.scp_exe -CommandName "scp" -CandidatePaths @(
        "C:\Program Files\Git\usr\bin\scp.exe",
        "D:\Program Files\Git\usr\bin\scp.exe",
        (Join-Path $env:SystemRoot "System32\OpenSSH\scp.exe")
    )

    if (-not $cfg.host -or -not $cfg.ssh_password) {
        throw "Missing deploy host/password. Configure gitignored deploy.local.json or AERO7_HOST/AERO7_SSH_PASS."
    }
    return $cfg
}

function Invoke-WithAskPass {
    param([hashtable]$Cfg, [scriptblock]$Body)
    $askPass = Join-Path $env:TEMP ("aero7_dwm_askpass_" + [guid]::NewGuid().ToString("N") + ".cmd")
    $oldAskPass = $env:SSH_ASKPASS
    $oldReq = $env:SSH_ASKPASS_REQUIRE
    $oldDisp = $env:DISPLAY
    try {
        $escapedPass = $Cfg.ssh_password.Replace("%", "%%").Replace("^", "^^").Replace("&", "^&").Replace("|", "^|").Replace("<", "^<").Replace(">", "^>")
        Set-Content -Path $askPass -Encoding ASCII -Value "@echo off`r`necho $escapedPass"
        $env:SSH_ASKPASS = $askPass
        $env:SSH_ASKPASS_REQUIRE = "force"
        $env:DISPLAY = "none"
        & $Body
    } finally {
        if (Test-Path -LiteralPath $askPass) { Remove-Item -Force $askPass -ErrorAction SilentlyContinue }
        $env:SSH_ASKPASS = $oldAskPass
        $env:SSH_ASKPASS_REQUIRE = $oldReq
        $env:DISPLAY = $oldDisp
    }
}

function Invoke-RemoteSsh {
    param([hashtable]$Cfg, [string]$RemoteCmd)
    $target = "$($Cfg.ssh_user)@$($Cfg.host)"
    $sshOpts = @("-n", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10")
    Invoke-WithAskPass -Cfg $Cfg -Body {
        & $Cfg.ssh_exe @sshOpts $target $RemoteCmd
        if ($LASTEXITCODE -ne 0) { throw "SSH command failed with exit code $LASTEXITCODE" }
    }
}

function Invoke-RemoteScpUpload {
    param([hashtable]$Cfg, [string]$LocalPath, [string]$RemotePath)
    $dest = "$($Cfg.ssh_user)@$($Cfg.host):$RemotePath"
    $scpOpts = @("-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10")
    Invoke-WithAskPass -Cfg $Cfg -Body {
        & $Cfg.scp_exe @scpOpts $LocalPath $dest
        if ($LASTEXITCODE -ne 0) { throw "SCP upload failed with exit code $LASTEXITCODE" }
    }
}

function Invoke-RemoteScpDownload {
    param([hashtable]$Cfg, [string]$RemotePath, [string]$LocalPath)
    $src = "$($Cfg.ssh_user)@$($Cfg.host):$RemotePath"
    $scpOpts = @("-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10")
    Invoke-WithAskPass -Cfg $Cfg -Body {
        & $Cfg.scp_exe @scpOpts $src $LocalPath
        if ($LASTEXITCODE -ne 0) { throw "SCP download failed with exit code $LASTEXITCODE" }
    }
}

function Sync-DwmSource {
    param([hashtable]$Cfg, [string]$BuildDir)
    if ($SkipSync) { return }
    if (-not (Test-Path -LiteralPath $LocalDwmDir)) {
        throw "Local aero7-dwm directory not found: $LocalDwmDir"
    }
    $tarPath = Join-Path $env:TEMP ("aero7-dwm-src-" + [guid]::NewGuid().ToString("N").Substring(0, 8) + ".tar.gz")
    if (Test-Path -LiteralPath $tarPath) { Remove-Item -Force $tarPath }
    Write-Host "[local] Archiving aero7-dwm/ (excluding target/) -> $tarPath"
    & tar --exclude="target" --exclude=".git" -czf $tarPath -C $LocalDwmDir .
    if ($LASTEXITCODE -ne 0) { throw "tar failed ($LASTEXITCODE)" }
    try {
        Invoke-RemoteScpUpload -Cfg $Cfg -LocalPath $tarPath -RemotePath "/tmp/aero7-dwm-src.tar.gz"
        $u = $Cfg.desktop_user
        $syncCmd = @(
            "mkdir -p '$BuildDir'",
            "rm -rf '$BuildDir/crates' '$BuildDir/src' '$BuildDir/protocols' '$BuildDir/packaging' '$BuildDir/scripts' '$BuildDir/tests'",
            "tar -xzf /tmp/aero7-dwm-src.tar.gz -C '$BuildDir'",
            "rm -f /tmp/aero7-dwm-src.tar.gz",
            "chown -R ${u}:${u} '$BuildDir'",
            "echo '[aero7-dwm] Synced source to $BuildDir (preserved target/ cache)'"
        ) -join " && "
        Invoke-RemoteSsh -Cfg $Cfg -RemoteCmd $syncCmd
    } finally {
        if (Test-Path -LiteralPath $tarPath) { Remove-Item -Force $tarPath -ErrorAction SilentlyContinue }
    }
}

function Invoke-RemoteBash {
    param([hashtable]$Cfg, [string]$ScriptBody)
    $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes(($ScriptBody -replace "`r`n", "`n")))
    Invoke-RemoteSsh -Cfg $Cfg -RemoteCmd "echo '$b64' | base64 -d | bash"
}

function Build-DwmRemote {
    param([hashtable]$Cfg, [string]$BuildDir)
    if ($SkipBuild) { return }
    Sync-DwmSource -Cfg $Cfg -BuildDir $BuildDir
    $u = $Cfg.desktop_user
    $profileFlag = if ($DebugBuild) { "" } else { "--release" }
    Write-Host "[remote] Running cargo build $profileFlag --bins in $BuildDir..."
    $script = @"
set -e
cd '$BuildDir'
if ! runuser -u $u -- env HOME=/home/$u cargo build $profileFlag --bins --offline; then
    runuser -u $u -- env HOME=/home/$u cargo build $profileFlag --bins
fi
"@
    Invoke-RemoteBash -Cfg $Cfg -ScriptBody $script
}

function Resolve-LocalOutPath {
    param([string]$Requested, [string]$DefaultName)
    if (-not $Requested) {
        $dir = Join-Path $RepoRoot "build\captures"
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        return (Join-Path $dir $DefaultName)
    }
    $resolved = if ([System.IO.Path]::IsPathRooted($Requested)) { $Requested } else { Join-Path $RepoRoot $Requested }
    $parent = Split-Path -Parent $resolved
    if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    return $resolved
}

function Build-SpawnArgsString {
    param([string[]]$Cmds)
    if (-not $Cmds -or $Cmds.Count -eq 0) { return "" }
    $parts = New-Object System.Collections.Generic.List[string]
    foreach ($c in $Cmds) {
        $escaped = $c.Replace("'", "'\\''")
        $parts.Add("--cmd '$escaped'")
    }
    return ($parts -join " ")
}

$cfg = Load-DeployConfig
$u = $cfg.desktop_user
$uid = $cfg.desktop_uid
if (-not $RemoteBuildDir) { $RemoteBuildDir = "/home/$u/aero7-dwm-build" }
$profileDir = if ($DebugBuild) { "debug" } else { "release" }
$dwmBin = "$RemoteBuildDir/target/$profileDir/aero7-dwm"

switch ($Action) {
    "status" {
        $cmd = @(
            "echo HOST=`$(hostname)",
            "rustc --version && cargo --version",
            "ls -lh '$dwmBin' /usr/local/bin/aero7-dwm /usr/share/wayland-sessions/aero7-dwm.desktop 2>/dev/null || true",
            "du -sh '$RemoteBuildDir/target' 2>/dev/null || echo 'no target cache yet'",
            "loginctl list-sessions --no-legend"
        ) -join " ; "
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd $cmd
    }

    "sync" {
        Sync-DwmSource -Cfg $cfg -BuildDir $RemoteBuildDir
    }

    "build" {
        Build-DwmRemote -Cfg $cfg -BuildDir $RemoteBuildDir
    }

    "test" {
        Sync-DwmSource -Cfg $cfg -BuildDir $RemoteBuildDir
        $script = @"
set -e
cd '$RemoteBuildDir'
if ! runuser -u $u -- env HOME=/home/$u cargo test --workspace --offline; then
    runuser -u $u -- env HOME=/home/$u cargo test --workspace
fi
"@
        Invoke-RemoteBash -Cfg $cfg -ScriptBody $script
    }

    "nested" {
        Build-DwmRemote -Cfg $cfg -BuildDir $RemoteBuildDir
        $spawnStr = Build-SpawnArgsString -Cmds $SpawnCmds
        $capSec = [Math]::Max(1, [int][Math]::Round($CaptureDelayMs / 1000.0))
        $remotePng = "/tmp/aero7_dwm_nested_cap.png"
        $doCap = [bool]$OutPath

        $nestedScript = @"
set -u
rm -f /tmp/aero7_dwm_nested.log $remotePng
runuser -u $u -- env XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus WAYLAND_DISPLAY=wayland-0 '$dwmBin' --nested --width $Width --height $Height --exit-after-ms $ExitAfterMs $spawnStr $ExtraArgs >/tmp/aero7_dwm_nested.log 2>&1 &
DWM_PID=`$!
"@
        if ($doCap) {
            $nestedScript += "`nsleep $capSec`nCARD=`$(for st in /sys/class/drm/card*-*/status; do [ `"`$(cat `"`$st`" 2>/dev/null)`" = `"connected`" ] && basename `"`$(dirname `"`$st`")`" | cut -d- -f1 && break; done); CARD=`"/dev/dri/`${CARD:-card0}`"`nffmpeg -hide_banner -loglevel error -init_hw_device vulkan -device `"`$CARD`" -f kmsgrab -i - -vf 'hwmap=derive_device=vulkan,hwdownload,format=bgr0' -frames:v 1 -update 1 -y $remotePng || ffmpeg -hide_banner -loglevel error -device `"`$CARD`" -f kmsgrab -i - -vf 'hwdownload,format=bgr0' -frames:v 1 -update 1 -y $remotePng || true`n"
        }
        $nestedScript += "`nwait `$DWM_PID || true`necho '--- /tmp/aero7_dwm_nested.log (tail) ---'`ntail -n $Lines /tmp/aero7_dwm_nested.log || true`n"
        Invoke-RemoteBash -Cfg $cfg -ScriptBody $nestedScript

        if ($doCap) {
            $localPng = Resolve-LocalOutPath -Requested $OutPath -DefaultName "aero7_dwm_nested.png"
            Invoke-RemoteScpDownload -Cfg $cfg -RemotePath $remotePng -LocalPath $localPng
            Invoke-RemoteSsh -Cfg $cfg -RemoteCmd "rm -f $remotePng" | Out-Null
            Write-Host "[aero7-dwm] Captured nested screenshot -> $localPng"
        }
    }

    "kms-test" {
        Build-DwmRemote -Cfg $cfg -BuildDir $RemoteBuildDir
        $spawnStr = Build-SpawnArgsString -Cmds $SpawnCmds
        $capSec = [Math]::Max(1, [int][Math]::Round($CaptureDelayMs / 1000.0))
        $remotePng = "/tmp/aero7_dwm_kms_cap.png"
        $doCap = [bool]$OutPath

        # Always guarantee chvt back to ReturnVt via shell trap so GNOME session is never stranded.
        # Launch via systemd-run under PID 1 with TTYPath=/dev/tty$Vt (without PAMName on systemd-run,
        # letting `runuser -l` invoke pam_systemd.so) so libseat acquires a genuine seat0/tty$Vt DRM Master.
        $kmsScript = @"
set -u
UNIT="aero7-dwm-kms-`$(date +%s)"
cleanup() {
    systemctl stop "`$UNIT.service" >/dev/null 2>&1 || true
    systemctl reset-failed "`$UNIT.service" >/dev/null 2>&1 || true
    chvt $ReturnVt >/dev/null 2>&1 || true
}
trap cleanup EXIT
rm -f /tmp/aero7_dwm_kms.log $remotePng
chvt $Vt
sleep 0.4
INNER_CMD="exec '$dwmBin' --kms --exit-after-ms $ExitAfterMs $spawnStr $ExtraArgs >/tmp/aero7_dwm_kms.log 2>&1"
systemd-run --unit="`$UNIT" --quiet --collect \
    --property=TTYPath=/dev/tty$Vt \
    --property=StandardInput=tty-force \
    --setenv=XDG_SEAT=seat0 \
    --setenv=XDG_VTNR=$Vt \
    /usr/sbin/runuser -l $u -c "`$INNER_CMD"
"@
        if ($doCap) {
            $kmsScript += "`nsleep $capSec`nCARD=`$(for st in /sys/class/drm/card*-*/status; do [ `"`$(cat `"`$st`" 2>/dev/null)`" = `"connected`" ] && basename `"`$(dirname `"`$st`")`" | cut -d- -f1 && break; done); CARD=`"/dev/dri/`${CARD:-card0}`"`nffmpeg -hide_banner -loglevel error -init_hw_device vulkan -device `"`$CARD`" -f kmsgrab -i - -vf 'hwmap=derive_device=vulkan,hwdownload,format=bgr0' -frames:v 1 -update 1 -y $remotePng || ffmpeg -hide_banner -loglevel error -device `"`$CARD`" -f kmsgrab -i - -vf 'hwdownload,format=bgr0' -frames:v 1 -update 1 -y $remotePng || true`n"
        }
        $capDeduct = if ($doCap) { $CaptureDelayMs } else { 0 }
        $waitSec = [Math]::Max(2, [int][Math]::Ceiling(($ExitAfterMs - $capDeduct) / 1000.0) + 2)
        $kmsScript += "`nfor _i in `$(seq 1 $waitSec); do systemctl is-active --quiet `"`$UNIT.service`" || break; sleep 1; done`necho '--- /tmp/aero7_dwm_kms.log (tail) ---'`ntail -n $Lines /tmp/aero7_dwm_kms.log || true`n"
        $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes(($kmsScript -replace "`r`n", "`n")))
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd "echo '$b64' | base64 -d | bash"

        if ($doCap) {
            $localPng = Resolve-LocalOutPath -Requested $OutPath -DefaultName "aero7_dwm_kms.png"
            Invoke-RemoteScpDownload -Cfg $cfg -RemotePath $remotePng -LocalPath $localPng
            Invoke-RemoteSsh -Cfg $cfg -RemoteCmd "rm -f $remotePng" | Out-Null
            Write-Host "[aero7-dwm] Captured bare-metal KMS screenshot -> $localPng"
        }
    }

    "install-session" {
        Build-DwmRemote -Cfg $cfg -BuildDir $RemoteBuildDir
        $demoBin = "$RemoteBuildDir/target/$profileDir/aero7-dwm-demo"
        $lockBin = "$RemoteBuildDir/target/$profileDir/aero7-dwm-lock"
        $cmd = @(
            "install -m 0755 '$dwmBin' /usr/local/bin/aero7-dwm",
            "if [ -f '$demoBin' ]; then install -m 0755 '$demoBin' /usr/local/bin/aero7-dwm-demo; fi",
            "if [ -f '$lockBin' ]; then install -m 0755 '$lockBin' /usr/local/bin/aero7-dwm-lock; fi",
            "if [ -f '$RemoteBuildDir/scripts/aero7-dwm-dbus-bridge.py' ]; then install -m 0755 '$RemoteBuildDir/scripts/aero7-dwm-dbus-bridge.py' /usr/local/bin/aero7-dwm-dbus-bridge; fi",
            "if [ -f '$RemoteBuildDir/scripts/xdg-desktop-portal-aero7.py' ]; then install -m 0755 '$RemoteBuildDir/scripts/xdg-desktop-portal-aero7.py' /usr/local/bin/xdg-desktop-portal-aero7; fi",
            "if [ -f '$RemoteBuildDir/scripts/soak_test.sh' ]; then install -m 0755 '$RemoteBuildDir/scripts/soak_test.sh' /usr/local/bin/aero7-dwm-soak; fi",
            "if [ -f '$RemoteBuildDir/packaging/aero7-dwm-session' ]; then install -m 0755 '$RemoteBuildDir/packaging/aero7-dwm-session' /usr/local/bin/aero7-dwm-session; fi",
            "mkdir -p /usr/share/xdg-desktop-portal/portals /usr/share/dbus-1/services",
            "if [ -f '$RemoteBuildDir/packaging/aero7.portal' ]; then install -m 0644 '$RemoteBuildDir/packaging/aero7.portal' /usr/share/xdg-desktop-portal/portals/aero7.portal; fi",
            "if [ -f '$RemoteBuildDir/packaging/aero7dwm-portals.conf' ]; then install -m 0644 '$RemoteBuildDir/packaging/aero7dwm-portals.conf' /usr/share/xdg-desktop-portal/aero7dwm-portals.conf; fi",
            "if [ -f '$RemoteBuildDir/packaging/org.freedesktop.impl.portal.desktop.aero7.service' ]; then install -m 0644 '$RemoteBuildDir/packaging/org.freedesktop.impl.portal.desktop.aero7.service' /usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service; fi",
            "install -m 0644 '$RemoteBuildDir/packaging/aero7-dwm.desktop' /usr/share/wayland-sessions/aero7-dwm.desktop",
            "echo '[aero7-dwm] Installed aero7-dwm v0.6.0 RC + portal + soak + session + GDM aero7-dwm.desktop (GNOME session & gnome-portals.conf untouched)'"
        ) -join " && "
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd $cmd
    }

    "logs" {
        $cmd = "echo '=== nested log ==='; tail -n $Lines /tmp/aero7_dwm_nested.log 2>/dev/null || echo '(none)'; echo '=== kms log ==='; tail -n $Lines /tmp/aero7_dwm_kms.log 2>/dev/null || echo '(none)'"
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd $cmd
    }
}
