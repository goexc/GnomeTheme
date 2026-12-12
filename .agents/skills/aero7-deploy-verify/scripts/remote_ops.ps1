<#
.SYNOPSIS
  Credential-free Windows PowerShell 5.1 remote operations helper for Aero7 Glass Suite.
  Reads connection info from gitignored deploy.local.json (or env vars / gitignored AGENTS.md).
.EXAMPLE
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action status
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action deploy
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action sync -Target extension
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action logs -Since "10 min ago"
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action gsettings -ExtraArgs "get org.gnome.shell enabled-extensions"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("status", "deploy", "sync", "logs", "gsettings", "smoke", "rollback")]
    [string]$Action,

    [ValidateSet("extension", "themes", "explorer", "taskmgr", "apps", "all")]
    [string]$Target = "extension",

    [switch]$SkipBuild,
    [switch]$SkipByoa,
    [switch]$WithGdm,
    [switch]$RestoreGdm,
    [string]$Since = "10 min ago",
    [int]$Lines = 60,
    [string]$ExtraArgs = "",
    [string]$AeroKey = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")).Path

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
    if (Test-Path $localJson) {
        $j = Get-Content -Raw -Encoding UTF8 $localJson | ConvertFrom-Json
        foreach ($k in @("host", "ssh_user", "ssh_password", "desktop_user", "desktop_uid", "ssh_exe", "scp_exe")) {
            if (-not $cfg[$k] -and $j.PSObject.Properties.Name -contains $k) {
                $cfg[$k] = [string]$j.$k
            }
        }
    }

    $agentsMd = Join-Path $RepoRoot "AGENTS.md"
    if ((-not $cfg.host -or -not $cfg.ssh_password) -and (Test-Path $agentsMd)) {
        $txt = Get-Content -Raw -Encoding UTF8 $agentsMd
        if (-not $cfg.host -and $txt -match "IP\*\*:\s*``([^``]+)``") { $cfg.host = $Matches[1] }
        if (-not $cfg.ssh_user -and $txt -match "SSH 账号\*\*:\s*``([^``]+)``") { $cfg.ssh_user = $Matches[1] }
        if (-not $cfg.ssh_password -and $txt -match "SSH 密码\*\*:\s*``([^``]+)``") { $cfg.ssh_password = $Matches[1] }
        if (-not $cfg.desktop_user -and $txt -match "桌面用户\*\*:\s*``([^``]+)``") { $cfg.desktop_user = $Matches[1] }
        if (-not $cfg.desktop_uid -and $txt -match "UID\s*``(\d+)``") { $cfg.desktop_uid = $Matches[1] }
    }

    if (-not $cfg.ssh_user) { $cfg.ssh_user = "root" }
    if (-not $cfg.desktop_user) { $cfg.desktop_user = "d" }
    if (-not $cfg.desktop_uid) { $cfg.desktop_uid = "1000" }
    if (-not $cfg.ssh_exe) { $cfg.ssh_exe = "D:\Program Files\Git\usr\bin\ssh.exe" }
    if (-not $cfg.scp_exe) { $cfg.scp_exe = "D:\Program Files\Git\usr\bin\scp.exe" }

    if (-not $cfg.host -or -not $cfg.ssh_password) {
        throw "Missing deploy host/password. Configure gitignored deploy.local.json or AERO7_HOST/AERO7_SSH_PASS env vars."
    }
    return $cfg
}

function Invoke-WithAskPass {
    param(
        [hashtable]$Cfg,
        [scriptblock]$Body
    )
    $askPass = Join-Path $env:TEMP ("aero7_askpass_" + [guid]::NewGuid().ToString("N") + ".cmd")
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
        if (Test-Path $askPass) { Remove-Item -Force $askPass -ErrorAction SilentlyContinue }
        $env:SSH_ASKPASS = $oldAskPass
        $env:SSH_ASKPASS_REQUIRE = $oldReq
        $env:DISPLAY = $oldDisp
    }
}

function Invoke-RemoteSsh {
    param([hashtable]$Cfg, [string]$RemoteCmd)
    $target = "$($Cfg.ssh_user)@$($Cfg.host)"
    $sshOpts = @("-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10")
    Invoke-WithAskPass -Cfg $Cfg -Body {
        & $Cfg.ssh_exe @sshOpts $target $RemoteCmd
        if ($LASTEXITCODE -ne 0) { throw "SSH command failed with exit code $LASTEXITCODE" }
    }
}

function Invoke-RemoteScp {
    param([hashtable]$Cfg, [string]$LocalPath, [string]$RemotePath)
    $dest = "$($Cfg.ssh_user)@$($Cfg.host):$RemotePath"
    $scpOpts = @("-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10")
    Invoke-WithAskPass -Cfg $Cfg -Body {
        & $Cfg.scp_exe @scpOpts $LocalPath $dest
        if ($LASTEXITCODE -ne 0) { throw "SCP failed with exit code $LASTEXITCODE" }
    }
}

function Invoke-LocalBuild {
    if ($SkipBuild) { return }
    Push-Location $RepoRoot
    try {
        Write-Host "[local] Running build.py..."
        & python "src/scripts/build.py"
        if ($LASTEXITCODE -ne 0) { throw "build.py failed ($LASTEXITCODE)" }
        if (-not $SkipByoa -and (Test-Path (Join-Path $RepoRoot "local-assets"))) {
            Write-Host "[local] Applying BYOA local overrides..."
            & python "src/tools/byoa_local_override.py"
            if ($LASTEXITCODE -ne 0) { throw "byoa_local_override.py failed ($LASTEXITCODE)" }
        }
    } finally {
        Pop-Location
    }
}

$cfg = Load-DeployConfig
$u = $cfg.desktop_user
$uid = $cfg.desktop_uid
$runUserPrefix = "runuser -u $u -- env XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus"

switch ($Action) {
    "status" {
        $cmd = "echo HOST=`$(hostname); loginctl list-sessions --no-legend; $runUserPrefix gnome-shell --version; $runUserPrefix gnome-extensions info aero7-glass@aero7-theme | grep -E 'State|Enabled|Version|Error' || true"
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd $cmd
    }

    "deploy" {
        Invoke-LocalBuild
        $tarPath = Join-Path $env:TEMP "aero7-dist.tar.gz"
        if (Test-Path $tarPath) { Remove-Item -Force $tarPath }
        Write-Host "[local] Archiving dist/ -> $tarPath"
        & tar -czf $tarPath -C (Join-Path $RepoRoot "dist") .
        if ($LASTEXITCODE -ne 0) { throw "tar failed ($LASTEXITCODE)" }
        try {
            Write-Host "[remote] Uploading archive..."
            Invoke-RemoteScp -Cfg $cfg -LocalPath $tarPath -RemotePath "/tmp/aero7-dist.tar.gz"
            $gdmFlag = if ($WithGdm) { " --with-gdm" } else { "" }
            $remoteCmd = "rm -rf /tmp/aero7-dist && mkdir -p /tmp/aero7-dist && tar -xzf /tmp/aero7-dist.tar.gz -C /tmp/aero7-dist && bash /tmp/aero7-dist/install.sh --user $u$gdmFlag"
            Invoke-RemoteSsh -Cfg $cfg -RemoteCmd $remoteCmd
        } finally {
            if (Test-Path $tarPath) { Remove-Item -Force $tarPath -ErrorAction SilentlyContinue }
        }
    }

    "sync" {
        Invoke-LocalBuild
        $targets = if ($Target -eq "all") { @("extension", "themes", "explorer", "taskmgr", "apps") } else { @($Target) }
        $tarPath = Join-Path $env:TEMP "aero7-sync.tar.gz"
        if (Test-Path $tarPath) { Remove-Item -Force $tarPath }
        $distDir = Join-Path $RepoRoot "dist"
        Write-Host "[local] Packing incremental targets: $($targets -join ', ')"
        & tar -czf $tarPath -C $distDir @targets
        if ($LASTEXITCODE -ne 0) { throw "tar failed ($LASTEXITCODE)" }
        try {
            Invoke-RemoteScp -Cfg $cfg -LocalPath $tarPath -RemotePath "/tmp/aero7-sync.tar.gz"
            $homeDir = "/home/$u"
            $steps = @(
                "rm -rf /tmp/aero7-sync && mkdir -p /tmp/aero7-sync && tar -xzf /tmp/aero7-sync.tar.gz -C /tmp/aero7-sync"
            )
            if ($targets -contains "extension") {
                $extDst = "$homeDir/.local/share/gnome-shell/extensions/aero7-glass@aero7-theme"
                $steps += "rm -rf '$extDst' && cp -r /tmp/aero7-sync/extension/aero7-glass@aero7-theme '$extDst' && glib-compile-schemas '$extDst/schemas' && chown -R ${u}:${u} '$extDst'"
            }
            if ($targets -contains "themes") {
                $steps += "rm -rf '$homeDir/.themes/Aero7-Glass' && cp -r /tmp/aero7-sync/themes/Aero7-Glass '$homeDir/.themes/Aero7-Glass' && cp /tmp/aero7-sync/themes/Aero7-Glass/gtk-4.0/gtk.css '$homeDir/.config/gtk-4.0/gtk.css' && chown -R ${u}:${u} '$homeDir/.themes/Aero7-Glass' '$homeDir/.config/gtk-4.0/gtk.css'"
            }
            if ($targets -contains "explorer") {
                $steps += "rm -rf '$homeDir/.local/share/aero7-explorer' && cp -r /tmp/aero7-sync/explorer '$homeDir/.local/share/aero7-explorer' && chmod +x '$homeDir/.local/share/aero7-explorer/aero7_explorer.py' && chown -R ${u}:${u} '$homeDir/.local/share/aero7-explorer'"
            }
            if ($targets -contains "taskmgr") {
                $steps += "rm -rf '$homeDir/.local/share/aero7-taskmgr' && cp -r /tmp/aero7-sync/taskmgr '$homeDir/.local/share/aero7-taskmgr' && chmod +x '$homeDir/.local/share/aero7-taskmgr/aero7_taskmgr.py' && chown -R ${u}:${u} '$homeDir/.local/share/aero7-taskmgr'"
            }
            if ($targets -contains "apps") {
                $steps += "rm -rf '$homeDir/.local/share/aero7-apps' && cp -r /tmp/aero7-sync/apps '$homeDir/.local/share/aero7-apps' && chmod +x '$homeDir/.local/share/aero7-apps'/*/*.py && chown -R ${u}:${u} '$homeDir/.local/share/aero7-apps'"
            }
            $steps += "echo '[Aero7-Glass] Incremental sync done: $($targets -join ', ')'"
            Invoke-RemoteSsh -Cfg $cfg -RemoteCmd ($steps -join " && ")
        } finally {
            if (Test-Path $tarPath) { Remove-Item -Force $tarPath -ErrorAction SilentlyContinue }
        }
    }

    "logs" {
        $cmd = "journalctl _UID=$uid --since '$Since' --no-pager -n 300 | grep -iE 'aero7|JS ERROR|JS LOG|gjs|gnome-shell' | tail -n $Lines || true"
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd $cmd
    }

    "gsettings" {
        if ($AeroKey) {
            $schemaDir = "/home/$u/.local/share/gnome-shell/extensions/aero7-glass@aero7-theme/schemas"
            $gcmd = if ($ExtraArgs) {
                "gsettings --schemadir '$schemaDir' set org.gnome.shell.extensions.aero7-glass $AeroKey $ExtraArgs"
            } else {
                "gsettings --schemadir '$schemaDir' get org.gnome.shell.extensions.aero7-glass $AeroKey"
            }
        } elseif ($ExtraArgs) {
            $gcmd = "gsettings $ExtraArgs"
        } else {
            $schemaDir = "/home/$u/.local/share/gnome-shell/extensions/aero7-glass@aero7-theme/schemas"
            $gcmd = "gsettings --schemadir '$schemaDir' list-recursively org.gnome.shell.extensions.aero7-glass"
        }
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd "$runUserPrefix $gcmd"
    }

    "smoke" {
        $cmd = "$runUserPrefix python3 -c `"import gi; gi.require_version('Gtk','4.0'); from gi.repository import Gtk; print('GTK4 OK:', Gtk.get_major_version(), Gtk.get_minor_version())`" && $runUserPrefix gnome-extensions info aero7-glass@aero7-theme | grep -E 'State|Enabled|Error' || true"
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd $cmd
    }

    "rollback" {
        $gdmFlag = if ($RestoreGdm) { " --restore-gdm" } else { "" }
        $cmd = "if [ -f /tmp/aero7-dist/uninstall.sh ]; then bash /tmp/aero7-dist/uninstall.sh --user $u$gdmFlag; else echo 'ERROR: /tmp/aero7-dist/uninstall.sh not found'; exit 1; fi"
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd $cmd
    }
}
