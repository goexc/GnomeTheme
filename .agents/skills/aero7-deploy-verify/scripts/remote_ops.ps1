<#
.SYNOPSIS
  Credential-free Windows PowerShell 5.1 remote operations helper for Aero7 Glass Suite.
  Reads connection info from gitignored deploy.local.json (or env vars / gitignored AGENTS.md).
.EXAMPLE
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action status
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action deploy
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action sync -Target extension
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action smoke
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action verify
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action logs -Since "10 min ago"
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action gsettings -ExtraArgs "get org.gnome.shell enabled-extensions"
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action capture -Vm alma -OutPath build/captures/alma.png
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action capture -Vm both -OutPath build/captures
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action ui -UiScene start-menu
  powershell -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action visual-loop -Target extension -UiScene start-menu -OutPath build/captures/start.png
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet(
        "status", "deploy", "sync", "logs", "gsettings", "smoke", "verify", "rollback",
        "capture", "ui", "visual-loop", "optical-audit",
        "win7-uxtheme", "win7-inspect", "win7-scene", "win7-motion", "win7-calibrate", "alma-motion"
    )]
    [string]$Action,

    [ValidateSet("extension", "logon", "themes", "explorer", "taskmgr", "apps", "atlas", "msstyles", "all")]
    [string]$Target = "extension",

    [ValidateSet("alma", "win7", "both")]
    [string]$Vm = "alma",

    [ValidateSet(
        "none", "desktop", "start-menu", "flip3d", "esc", "click", "rclick", "hover", "drag", "close-apps",
        "alt-tab", "win-d", "win-space", "win-p", "win-up", "win-down", "win-left", "win-right",
        "explorer", "control-panel", "taskmgr", "shutdown", "snipping",
        "calc", "notepad", "photoviewer", "run", "gadgets", "prefs"
    )]
    [string]$UiScene = "none",

    [string]$Win7Scene = "desktop",
    [string]$Roi = "0,1040,560,400",
    [int]$DurationMs = 1000,
    [int]$TriggerDelayMs = 150,
    [switch]$ForceRebuildOracle,

    [string]$OutPath = "",
    [int]$WaitMs = 1400,
    [switch]$SkipSync,
    [switch]$AlsoCaptureWin7,
    [switch]$CleanupAfter,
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

function Resolve-OpenSshExecutable {
    param(
        [string]$Configured,
        [string]$CommandName,
        [string[]]$CandidatePaths
    )
    if ($Configured -and (Test-Path -LiteralPath $Configured)) {
        return $Configured
    }
    $cmd = Get-Command $CommandName -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -and (Test-Path -LiteralPath $cmd.Source)) {
        return $cmd.Source
    }
    foreach ($cand in $CandidatePaths) {
        if ($cand -and (Test-Path -LiteralPath $cand)) {
            return $cand
        }
    }
    return $Configured
}

function Load-DeployConfig {
    $cfg = [ordered]@{
        host                = $env:AERO7_HOST
        ssh_user            = $env:AERO7_SSH_USER
        ssh_password        = $env:AERO7_SSH_PASS
        desktop_user        = $env:AERO7_DESKTOP_USER
        desktop_uid         = $env:AERO7_DESKTOP_UID
        target_type         = $env:AERO7_TARGET_TYPE
        capture_mode        = $env:AERO7_CAPTURE_MODE
        ssh_exe             = $env:AERO7_SSH_EXE
        scp_exe             = $env:AERO7_SCP_EXE
        vmrun_exe           = $env:AERO7_VMRUN_EXE
        alma_vmx            = $env:AERO7_ALMA_VMX
        alma_guest_user     = $env:AERO7_ALMA_GUEST_USER
        alma_guest_password = $env:AERO7_ALMA_GUEST_PASS
        win7_vmx            = $env:AERO7_WIN7_VMX
        win7_host           = $env:AERO7_WIN7_HOST
        win7_guest_user     = $env:AERO7_WIN7_USER
        win7_guest_password = $env:AERO7_WIN7_PASS
    }

    $localJson = Join-Path $RepoRoot "deploy.local.json"
    if (Test-Path $localJson) {
        $j = Get-Content -Raw -Encoding UTF8 $localJson | ConvertFrom-Json
        foreach ($k in @("host", "ssh_user", "ssh_password", "desktop_user", "desktop_uid", "target_type", "capture_mode", "ssh_exe", "scp_exe")) {
            if (-not $cfg[$k] -and $j.PSObject.Properties.Name -contains $k) {
                $cfg[$k] = [string]$j.$k
            }
        }
        if ($j.PSObject.Properties.Name -contains "vmware" -and $null -ne $j.vmware) {
            $vm = $j.vmware
            foreach ($vk in @("vmrun_exe", "alma_vmx", "alma_guest_user", "alma_guest_password", "win7_vmx", "win7_host", "win7_guest_user", "win7_guest_password")) {
                if (-not $cfg[$vk] -and $vm.PSObject.Properties.Name -contains $vk) {
                    $cfg[$vk] = [string]$vm.$vk
                }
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
    if (-not $cfg.alma_guest_user) { $cfg.alma_guest_user = $cfg.desktop_user }
    if (-not $cfg.alma_guest_password) { $cfg.alma_guest_password = $cfg.ssh_password }

    if (-not $cfg.vmrun_exe) {
        $vmCandidates = @(
            "C:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe",
            "C:\Program Files\VMware\VMware Workstation\vmrun.exe",
            "D:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe",
            "D:\Program Files\VMware\VMware Workstation\vmrun.exe"
        )
        $foundVmrun = $vmCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
        if (-not $foundVmrun) {
            $cmdVmrun = Get-Command vmrun.exe -ErrorAction SilentlyContinue
            if ($cmdVmrun) { $foundVmrun = $cmdVmrun.Source }
        }
        if (-not $foundVmrun) {
            $regVm = Get-ItemProperty "HKLM:\SOFTWARE\WOW6432Node\VMware, Inc.\VMware Workstation" -ErrorAction SilentlyContinue
            if ($regVm -and $regVm.InstallPath) {
                $regCandidate = Join-Path $regVm.InstallPath "vmrun.exe"
                if (Test-Path $regCandidate) { $foundVmrun = $regCandidate }
            }
        }
        if ($foundVmrun) { $cfg.vmrun_exe = $foundVmrun }
    }

    return $cfg
}

function Assert-SshConfig {
    param([hashtable]$Cfg)
    if (-not $Cfg.host -or -not $Cfg.ssh_password) {
        throw "Missing deploy host/password. Configure gitignored deploy.local.json or AERO7_HOST/AERO7_SSH_PASS env vars."
    }
    if (-not $Cfg.ssh_exe -or -not (Test-Path -LiteralPath $Cfg.ssh_exe)) {
        throw "ssh.exe not found. Install Git for Windows or Windows OpenSSH, or set ssh_exe in deploy.local.json / AERO7_SSH_EXE."
    }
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
    param(
        [hashtable]$Cfg,
        [string]$RemoteCmd,
        [string]$StdinText = $null
    )
    Assert-SshConfig -Cfg $Cfg
    $target = "$($Cfg.ssh_user)@$($Cfg.host)"
    $sshOpts = @("-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10")
    Invoke-WithAskPass -Cfg $Cfg -Body {
        if ($null -ne $StdinText) {
            $StdinText | & $Cfg.ssh_exe @sshOpts $target $RemoteCmd
        } else {
            & $Cfg.ssh_exe @sshOpts $target $RemoteCmd
        }
        if ($LASTEXITCODE -ne 0) { throw "SSH command failed with exit code $LASTEXITCODE" }
    }
}

function Invoke-RemoteScp {
    param([hashtable]$Cfg, [string]$LocalPath, [string]$RemotePath)
    Assert-SshConfig -Cfg $Cfg
    if (-not $Cfg.scp_exe -or -not (Test-Path -LiteralPath $Cfg.scp_exe)) {
        throw "scp.exe not found. Install Git for Windows or Windows OpenSSH, or set scp_exe in deploy.local.json / AERO7_SCP_EXE."
    }
    $dest = "$($Cfg.ssh_user)@$($Cfg.host):$RemotePath"
    $scpOpts = @("-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10")
    Invoke-WithAskPass -Cfg $Cfg -Body {
        & $Cfg.scp_exe @scpOpts $LocalPath $dest
        if ($LASTEXITCODE -ne 0) { throw "SCP failed with exit code $LASTEXITCODE" }
    }
}

function Invoke-RemoteScpDownload {
    param([hashtable]$Cfg, [string]$RemotePath, [string]$LocalPath)
    Assert-SshConfig -Cfg $Cfg
    if (-not $Cfg.scp_exe -or -not (Test-Path -LiteralPath $Cfg.scp_exe)) {
        throw "scp.exe not found. Install Git for Windows or Windows OpenSSH, or set scp_exe in deploy.local.json / AERO7_SCP_EXE."
    }
    $src = "$($Cfg.ssh_user)@$($Cfg.host):$RemotePath"
    $scpOpts = @("-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10")
    Invoke-WithAskPass -Cfg $Cfg -Body {
        & $Cfg.scp_exe @scpOpts $src $LocalPath
        if ($LASTEXITCODE -ne 0) { throw "SCP download failed with exit code $LASTEXITCODE" }
    }
}

function ConvertTo-Utf8Base64 {
    param([Parameter(Mandatory = $true)][string]$Text)
    $lfText = $Text -replace "`r`n", "`n"
    return [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($lfText))
}

function Invoke-RemotePython {
    param(
        [hashtable]$Cfg,
        [string]$PythonCode,
        [string]$EnvPrefix = "",
        [string]$RunnerPrefix = ""
    )
    $b64 = ConvertTo-Utf8Base64 -Text $PythonCode
    $prefix = ""
    if ($EnvPrefix) { $prefix += "$EnvPrefix " }
    if ($RunnerPrefix) { $prefix += "$RunnerPrefix " }
    # Pipe Base64 payload via SSH stdin + quote-free command: immune to PS 5.1 quote stripping AND argv length limits
    $remoteCmd = "${prefix}sh -c 'tr -dc A-Za-z0-9+/= | base64 -d | python3 -'"
    Invoke-RemoteSsh -Cfg $Cfg -RemoteCmd $remoteCmd -StdinText $b64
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

function Invoke-IncrementalSync {
    param(
        [hashtable]$Cfg,
        [string]$TargetName
    )
    Invoke-LocalBuild
    # Force [string[]] so PowerShell 5.1 never unrolls a single-element @($TargetName) into a bare System.String
    [string[]]$targets = if ($TargetName -eq "all") {
        @("extension", "themes", "explorer", "taskmgr", "apps")
    } else {
        @($TargetName)
    }
    $distDir = Join-Path $RepoRoot "dist"
    $syncCommonOnly = (($targets -contains "explorer") -or ($targets -contains "taskmgr")) -and -not ($targets -contains "apps")
    $packList = New-Object System.Collections.Generic.List[string]
    foreach ($t in $targets) {
        $relPack = if ($t -eq "logon") { "logon-extension" } else { $t }
        if (-not $packList.Contains($relPack)) {
            $packList.Add($relPack)
        }
    }
    if ($syncCommonOnly -and -not $packList.Contains("apps/common")) {
        $packList.Add("apps/common")
    }
    [string[]]$packEntries = $packList.ToArray()
    foreach ($entry in $packEntries) {
        $tPath = Join-Path $distDir ($entry -replace "/", "\")
        if (-not (Test-Path -LiteralPath $tPath)) {
            throw "Sync target directory not found in dist/: $tPath (re-run without -SkipBuild)"
        }
    }
    $tarPath = Join-Path $env:TEMP ("aero7-sync-" + [guid]::NewGuid().ToString("N").Substring(0, 8) + ".tar.gz")
    if (Test-Path $tarPath) { Remove-Item -Force $tarPath }
    Write-Host "[local] Packing incremental targets: $($targets -join ', ') (dist paths: $($packEntries -join ', '))"
    [string[]]$tarArgs = @("-czf", $tarPath, "-C", $distDir) + $packEntries
    & tar @tarArgs
    if ($LASTEXITCODE -ne 0) { throw "tar failed ($LASTEXITCODE)" }
    try {
        Invoke-RemoteScp -Cfg $Cfg -LocalPath $tarPath -RemotePath "/tmp/aero7-sync.tar.gz"
        $desktopUser = $Cfg.desktop_user
        $homeDir = "/home/$desktopUser"
        $steps = @(
            "rm -rf /tmp/aero7-sync && mkdir -p /tmp/aero7-sync && tar -xzf /tmp/aero7-sync.tar.gz -C /tmp/aero7-sync"
        )
        if ($targets -contains "extension") {
            $extDst = "$homeDir/.local/share/gnome-shell/extensions/aero7-glass@aero7-theme"
            $steps += "mkdir -p '$homeDir/.local/share/gnome-shell/extensions' && rm -rf '$extDst' && cp -r /tmp/aero7-sync/extension/aero7-glass@aero7-theme '$extDst' && glib-compile-schemas '$extDst/schemas' && chown -R ${desktopUser}:${desktopUser} '$extDst'"
        }
        if ($targets -contains "logon") {
            $gdmExtDst = "/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme"
            $userExtMods = "$homeDir/.local/share/gnome-shell/extensions/aero7-glass@aero7-theme/modules"
            $steps += "mkdir -p /usr/share/gnome-shell/extensions && rm -rf '$gdmExtDst' && cp -a /tmp/aero7-sync/logon-extension/aero7-logon@aero7-theme '$gdmExtDst' && find '$gdmExtDst' -type d -exec chmod 0755 {} + && find '$gdmExtDst' -type f -exec chmod 0644 {} + && if [ -d '$gdmExtDst/schemas' ] && command -v glib-compile-schemas >/dev/null 2>&1; then glib-compile-schemas '$gdmExtDst/schemas'; fi"
            $steps += "mkdir -p '$userExtMods' && cp -f /tmp/aero7-sync/logon-extension/aero7-logon@aero7-theme/logon*.js '$userExtMods/' && chown -R ${desktopUser}:${desktopUser} '$userExtMods'"
        }
        if ($targets -contains "themes") {
            $steps += "mkdir -p '$homeDir/.themes' '$homeDir/.config/gtk-4.0' && rm -rf '$homeDir/.themes/Aero7-Glass' && cp -r /tmp/aero7-sync/themes/Aero7-Glass '$homeDir/.themes/Aero7-Glass' && cp /tmp/aero7-sync/themes/Aero7-Glass/gtk-4.0/gtk.css '$homeDir/.config/gtk-4.0/gtk.css' && if [ -d /tmp/aero7-sync/themes/Aero7-Glass/gtk-4.0/assets ]; then mkdir -p '$homeDir/.config/gtk-4.0/assets' && cp -r /tmp/aero7-sync/themes/Aero7-Glass/gtk-4.0/assets/. '$homeDir/.config/gtk-4.0/assets/'; fi && chown -R ${desktopUser}:${desktopUser} '$homeDir/.themes/Aero7-Glass' '$homeDir/.config/gtk-4.0'"
        }
        if ($targets -contains "atlas") {
            $steps += "mkdir -p '$homeDir/.local/share/aero7-glass' && rm -rf '$homeDir/.local/share/aero7-glass/atlas' && cp -r /tmp/aero7-sync/atlas '$homeDir/.local/share/aero7-glass/atlas' && chown -R ${desktopUser}:${desktopUser} '$homeDir/.local/share/aero7-glass/atlas'"
        }
        if ($targets -contains "msstyles") {
            $steps += "mkdir -p '$homeDir/.local/share/aero7-glass' && rm -rf '$homeDir/.local/share/aero7-glass/msstyles' && cp -r /tmp/aero7-sync/msstyles '$homeDir/.local/share/aero7-glass/msstyles' && chown -R ${desktopUser}:${desktopUser} '$homeDir/.local/share/aero7-glass/msstyles'"
        }
        if ($syncCommonOnly) {
            $steps += "mkdir -p '$homeDir/.local/share/aero7-apps' && rm -rf '$homeDir/.local/share/aero7-apps/common' && cp -r /tmp/aero7-sync/apps/common '$homeDir/.local/share/aero7-apps/common' && chown ${desktopUser}:${desktopUser} '$homeDir/.local/share/aero7-apps' && chown -R ${desktopUser}:${desktopUser} '$homeDir/.local/share/aero7-apps/common'"
        }
        if ($targets -contains "explorer") {
            $steps += "mkdir -p '$homeDir/.local/share' && rm -rf '$homeDir/.local/share/aero7-explorer' && cp -r /tmp/aero7-sync/explorer '$homeDir/.local/share/aero7-explorer' && chmod +x '$homeDir/.local/share/aero7-explorer/aero7_explorer.py' && chown -R ${desktopUser}:${desktopUser} '$homeDir/.local/share/aero7-explorer'"
        }
        if ($targets -contains "taskmgr") {
            $steps += "mkdir -p '$homeDir/.local/share' && rm -rf '$homeDir/.local/share/aero7-taskmgr' && cp -r /tmp/aero7-sync/taskmgr '$homeDir/.local/share/aero7-taskmgr' && chmod +x '$homeDir/.local/share/aero7-taskmgr/aero7_taskmgr.py' && chown -R ${desktopUser}:${desktopUser} '$homeDir/.local/share/aero7-taskmgr'"
        }
        if ($targets -contains "apps") {
            $wrapperContent = "#!/usr/bin/env bash`nexport PYTHONPATH=`"$homeDir/.local/share/aero7-apps/common`${PYTHONPATH:+:`${PYTHONPATH}}`"`nexec python3 `"$homeDir/.local/share/aero7-apps/cmd/aero7_cmd.py`" `"`$@`"`n"
            $wrapperB64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($wrapperContent))
            $steps += "mkdir -p '$homeDir/.local/share' '$homeDir/.local/bin' '$homeDir/.local/share/applications' && rm -rf '$homeDir/.local/share/aero7-apps' && cp -r /tmp/aero7-sync/apps '$homeDir/.local/share/aero7-apps' && chmod +x '$homeDir/.local/share/aero7-apps'/*/*.py && echo '$wrapperB64' | base64 -d > '$homeDir/.local/bin/aero7-cmd' && chmod +x '$homeDir/.local/bin/aero7-cmd' && if [ -f '$homeDir/.local/share/aero7-apps/cmd/org.aero7.CommandPrompt.desktop.tmpl' ]; then sed 's|{{BIN_PATH}}|$homeDir/.local/bin/aero7-cmd|g' '$homeDir/.local/share/aero7-apps/cmd/org.aero7.CommandPrompt.desktop.tmpl' > '$homeDir/.local/share/applications/org.aero7.CommandPrompt.desktop'; rm -f '$homeDir/.local/share/aero7-apps/cmd/org.aero7.CommandPrompt.desktop.tmpl'; fi && chown -R ${desktopUser}:${desktopUser} '$homeDir/.local/share/aero7-apps' '$homeDir/.local/bin/aero7-cmd' '$homeDir/.local/share/applications/org.aero7.CommandPrompt.desktop'"
        }
        $steps += "echo '[Aero7-Glass] Incremental sync done: $($targets -join ', ')'"
        Invoke-RemoteSsh -Cfg $Cfg -RemoteCmd ($steps -join " && ")
    } finally {
        if (Test-Path $tarPath) { Remove-Item -Force $tarPath -ErrorAction SilentlyContinue }
    }
}

function Read-PngDimensions {
    param([Parameter(Mandatory = $true)][string]$FilePath)
    $fs = [System.IO.File]::OpenRead($FilePath)
    try {
        $buf = New-Object byte[] 24
        $read = $fs.Read($buf, 0, 24)
        if ($read -lt 24 -or $buf[0] -ne 0x89 -or $buf[1] -ne 0x50 -or $buf[2] -ne 0x4E -or $buf[3] -ne 0x47) {
            return $null
        }
        $w = ([int]$buf[16] -shl 24) -bor ([int]$buf[17] -shl 16) -bor ([int]$buf[18] -shl 8) -bor [int]$buf[19]
        $h = ([int]$buf[20] -shl 24) -bor ([int]$buf[21] -shl 16) -bor ([int]$buf[22] -shl 8) -bor [int]$buf[23]
        return @{ width = $w; height = $h }
    } finally {
        $fs.Dispose()
    }
}

function Resolve-CaptureTargetPath {
    param(
        [string]$BaseOut,
        [string]$VmTag,
        [string]$SceneTag,
        [bool]$Multiple
    )
    $defaultDir = Join-Path $RepoRoot "build\captures"
    $ts = Get-Date -Format "yyyyMMdd-HHmmss"
    $sceneSlug = if ($SceneTag -and $SceneTag -ne "none") { "-$SceneTag" } else { "" }

    if (-not $BaseOut) {
        New-Item -ItemType Directory -Force -Path $defaultDir | Out-Null
        return (Join-Path $defaultDir "${VmTag}${sceneSlug}-${ts}.png")
    }

    $resolved = if ([System.IO.Path]::IsPathRooted($BaseOut)) { $BaseOut } else { Join-Path $RepoRoot $BaseOut }
    if ($resolved.ToLowerInvariant().EndsWith(".png")) {
        $parent = Split-Path -Parent $resolved
        if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
        if ($Multiple) {
            $stem = [System.IO.Path]::GetFileNameWithoutExtension($resolved)
            return (Join-Path $parent "${stem}-${VmTag}.png")
        }
        return $resolved
    }

    New-Item -ItemType Directory -Force -Path $resolved | Out-Null
    return (Join-Path $resolved "${VmTag}${sceneSlug}-${ts}.png")
}

function Invoke-VmwareCaptureScreen {
    param(
        [hashtable]$Cfg,
        [ValidateSet("alma", "win7")][string]$VmName,
        [string]$OutputFile
    )
    $vmrun = $Cfg.vmrun_exe
    if (-not $vmrun -or -not (Test-Path -LiteralPath $vmrun)) {
        throw "VMware vmrun.exe not found. Configure vmware.vmrun_exe in gitignored deploy.local.json or AERO7_VMRUN_EXE."
    }

    if ($VmName -eq "alma") {
        $vmx = $Cfg.alma_vmx
        $gUser = $Cfg.alma_guest_user
        $gPass = $Cfg.alma_guest_password
    } else {
        $vmx = $Cfg.win7_vmx
        $gUser = $Cfg.win7_guest_user
        $gPass = $Cfg.win7_guest_password
    }

    if (-not $vmx -or -not (Test-Path -LiteralPath $vmx)) {
        throw "VMX file not configured or missing for '$VmName'. Set vmware.${VmName}_vmx in gitignored deploy.local.json."
    }
    if (-not $gUser -or -not $gPass) {
        throw "Guest credentials missing for '$VmName'. Set vmware.${VmName}_guest_user and vmware.${VmName}_guest_password in gitignored deploy.local.json."
    }

    $parent = Split-Path -Parent $OutputFile
    if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    if (Test-Path -LiteralPath $OutputFile) { Remove-Item -Force -LiteralPath $OutputFile }

    $out = & $vmrun -T ws -gu $gUser -gp $gPass captureScreen $vmx $OutputFile 2>&1
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $OutputFile)) {
        $hint = if ($VmName -eq "win7" -and $Cfg.win7_host) {
            " Fallback: connect via RDP (mstsc /v:$($Cfg.win7_host)) or verify VMware Tools is running inside the guest."
        } else {
            " Verify the VM is powered on and VMware Tools / open-vm-tools-desktop is running."
        }
        throw "vmrun captureScreen failed for '$VmName' (exit=$LASTEXITCODE): $($out -join ' ').$hint"
    }

    $dims = Read-PngDimensions -FilePath $OutputFile
    $size = (Get-Item -LiteralPath $OutputFile).Length
    $dimText = if ($dims) { "$($dims.width)x$($dims.height)" } else { "unknown" }
    Write-Host "[Aero7-Capture] $VmName -> $OutputFile ($dimText, $size bytes)"
    return $OutputFile
}

function Invoke-RemoteKmsCaptureScreen {
    param(
        [hashtable]$Cfg,
        [string]$OutputFile
    )
    $parent = Split-Path -Parent $OutputFile
    if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    if (Test-Path -LiteralPath $OutputFile) { Remove-Item -Force -LiteralPath $OutputFile }

    $remoteTmp = "/tmp/aero7-kms-cap-" + [guid]::NewGuid().ToString("N").Substring(0, 10) + ".png"
    $capPy = @'
import glob, os, subprocess, sys
out_path = os.environ["AERO7_CAP_OUT"]
card = None
for st in sorted(glob.glob("/sys/class/drm/card*-*/status")):
    try:
        if open(st, "r", encoding="utf-8").read().strip() == "connected":
            cname = os.path.basename(os.path.dirname(st)).split("-", 1)[0]
            cand = f"/dev/dri/{cname}"
            if os.path.exists(cand):
                card = cand
                break
    except OSError:
        pass
if not card:
    cards = sorted(glob.glob("/dev/dri/card*"))
    card = cards[0] if cards else "/dev/dri/card0"
# Try hardware Vulkan dmabuf detiling first (handles NVIDIA 16Bx2 / AMD / Intel tiled KMS modifiers cleanly),
# falling back to direct linear hwdownload when no Vulkan device is available.
attempts = [
    [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-init_hw_device", "vulkan",
        "-device", card, "-f", "kmsgrab", "-i", "-",
        "-vf", "hwmap=derive_device=vulkan,hwdownload,format=bgr0",
        "-frames:v", "1", "-update", "1", "-y", out_path,
    ],
    [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-device", card, "-f", "kmsgrab", "-i", "-",
        "-vf", "hwdownload,format=bgr0",
        "-frames:v", "1", "-update", "1", "-y", out_path,
    ],
]
last_err = ""
for cmd in attempts:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 0:
        sys.exit(0)
    last_err = res.stderr or f"ffmpeg kmsgrab failed (rc={res.returncode})"
sys.stderr.write(last_err + "\n")
sys.exit(1)
'@
    try {
        Invoke-RemotePython -Cfg $Cfg -EnvPrefix "AERO7_CAP_OUT=$remoteTmp" -PythonCode $capPy
        Invoke-RemoteScpDownload -Cfg $Cfg -RemotePath $remoteTmp -LocalPath $OutputFile
    } finally {
        try { Invoke-RemoteSsh -Cfg $Cfg -RemoteCmd "rm -f $remoteTmp" | Out-Null } catch {}
    }

    if (-not (Test-Path -LiteralPath $OutputFile)) {
        throw "Remote KMS capture failed: output PNG missing at $OutputFile"
    }
    $dims = Read-PngDimensions -FilePath $OutputFile
    $size = (Get-Item -LiteralPath $OutputFile).Length
    $dimText = if ($dims) { "$($dims.width)x$($dims.height)" } else { "unknown" }
    Write-Host "[Aero7-Capture] alma (kmsgrab) -> $OutputFile ($dimText, $size bytes)"
    return $OutputFile
}

function Invoke-CaptureTarget {
    param(
        [hashtable]$Cfg,
        [ValidateSet("alma", "win7")][string]$VmName,
        [string]$OutputFile
    )
    if ($VmName -eq "win7") {
        return (Invoke-VmwareCaptureScreen -Cfg $Cfg -VmName "win7" -OutputFile $OutputFile)
    }
    $mode = if ($Cfg.capture_mode) { $Cfg.capture_mode.ToLowerInvariant() } else { "auto" }
    $useKms = ($mode -eq "kmsgrab") -or ($mode -eq "auto" -and (-not $Cfg.alma_vmx -or -not (Test-Path -LiteralPath $Cfg.alma_vmx)))
    if ($useKms) {
        return (Invoke-RemoteKmsCaptureScreen -Cfg $Cfg -OutputFile $OutputFile)
    }
    return (Invoke-VmwareCaptureScreen -Cfg $Cfg -VmName "alma" -OutputFile $OutputFile)
}

function Assert-Win7VmwareConfig {
    param([hashtable]$Cfg)
    if (-not $Cfg.vmrun_exe -or -not (Test-Path -LiteralPath $Cfg.vmrun_exe)) {
        throw "VMware vmrun.exe not found. Configure vmware.vmrun_exe in gitignored deploy.local.json or AERO7_VMRUN_EXE."
    }
    if (-not $Cfg.win7_vmx -or -not (Test-Path -LiteralPath $Cfg.win7_vmx)) {
        throw "Win7 VMX file not configured or missing. Set vmware.win7_vmx in gitignored deploy.local.json."
    }
    if (-not $Cfg.win7_guest_user -or -not $Cfg.win7_guest_password) {
        throw "Win7 guest credentials missing. Set vmware.win7_guest_user and vmware.win7_guest_password in gitignored deploy.local.json."
    }
}

function Expand-TarArchive {
    param(
        [string]$TarPath,
        [string]$DestDir
    )
    New-Item -ItemType Directory -Force -Path $DestDir | Out-Null
    $visualDiff = Join-Path $PSScriptRoot "visual_diff.py"
    & python $visualDiff untar --tar $TarPath --dest $DestDir | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to extract tar archive $TarPath -> $DestDir"
    }
}

function Ensure-Win7OracleBinary {
    param(
        [hashtable]$Cfg,
        [switch]$ForceRebuild
    )
    Assert-Win7VmwareConfig -Cfg $Cfg
    $csPath = Join-Path $PSScriptRoot "win7_oracle.cs"
    if (-not (Test-Path -LiteralPath $csPath)) {
        throw "Win7 Oracle C# source missing: $csPath"
    }
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $csPath).Hash.Substring(0, 12).ToLowerInvariant()
    $guestExe = "C:\Windows\Temp\aero7_win7_oracle_${hash}.exe"
    $guestCs = "C:\Windows\Temp\aero7_win7_oracle_${hash}.cs"
    $guestBat = "C:\Windows\Temp\aero7_build_${hash}.bat"
    $guestBuildLog = "C:\Windows\Temp\aero7_build_${hash}.log"

    $vmrun = $Cfg.vmrun_exe
    $vmx = $Cfg.win7_vmx
    $gUser = $Cfg.win7_guest_user
    $gPass = $Cfg.win7_guest_password

    if (-not $ForceRebuild) {
        $existsOut = & $vmrun -T ws -gu $gUser -gp $gPass fileExistsInGuest $vmx $guestExe 2>&1
        if ($LASTEXITCODE -eq 0) {
            return $guestExe
        }
    }

    Write-Host "[Win7-Oracle] Compiling fresh guest oracle ($hash) inside Win7 VM..."
    $cpOut = & $vmrun -T ws -gu $gUser -gp $gPass CopyFileFromHostToGuest $vmx $csPath $guestCs 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "vmrun CopyFileFromHostToGuest failed for win7_oracle.cs: $($cpOut -join ' ')"
    }

    $localBat = Join-Path $env:TEMP "aero7_win7_build_${hash}.bat"
    $batText = @"
@echo off
set "CSC="
if exist "%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not defined CSC if exist "%SystemRoot%\Microsoft.NET\Framework\v4.0.30319\csc.exe" set "CSC=%SystemRoot%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not defined CSC if exist "%SystemRoot%\Microsoft.NET\Framework64\v3.5\csc.exe" set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v3.5\csc.exe"
if not defined CSC if exist "%SystemRoot%\Microsoft.NET\Framework\v3.5\csc.exe" set "CSC=%SystemRoot%\Microsoft.NET\Framework\v3.5\csc.exe"
if not defined CSC if exist "%SystemRoot%\Microsoft.NET\Framework64\v2.0.50727\csc.exe" set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v2.0.50727\csc.exe"
if not defined CSC if exist "%SystemRoot%\Microsoft.NET\Framework\v2.0.50727\csc.exe" set "CSC=%SystemRoot%\Microsoft.NET\Framework\v2.0.50727\csc.exe"
if not defined CSC (
  echo [ERROR] No .NET csc.exe found > "$guestBuildLog"
  exit /b 1
)
"%CSC%" /nologo /optimize+ /target:winexe /out:"$guestExe" /r:System.Drawing.dll /r:System.Windows.Forms.dll "$guestCs" > "$guestBuildLog" 2>&1
exit /b %ERRORLEVEL%
"@
    try {
        [System.IO.File]::WriteAllText($localBat, $batText, [System.Text.Encoding]::ASCII)
        $cpBat = & $vmrun -T ws -gu $gUser -gp $gPass CopyFileFromHostToGuest $vmx $localBat $guestBat 2>&1
        if ($LASTEXITCODE -ne 0) {
            throw "vmrun CopyFileFromHostToGuest failed for build bat: $($cpBat -join ' ')"
        }
        $runOut = & $vmrun -T ws -gu $gUser -gp $gPass runProgramInGuest $vmx "C:\Windows\System32\cmd.exe" "/c" $guestBat 2>&1
        if ($LASTEXITCODE -ne 0) {
            $localLog = Join-Path $env:TEMP "aero7_win7_build_${hash}.log"
            & $vmrun -T ws -gu $gUser -gp $gPass CopyFileFromGuestToHost $vmx $guestBuildLog $localLog 2>$null | Out-Null
            $logBody = if (Test-Path -LiteralPath $localLog) { Get-Content -Raw -LiteralPath $localLog } else { "" }
            if (Test-Path -LiteralPath $localLog) { Remove-Item -Force -LiteralPath $localLog -ErrorAction SilentlyContinue }
            throw "Win7 guest csc.exe compile failed (exit=$LASTEXITCODE): $($runOut -join ' ') | $logBody"
        }
    } finally {
        if (Test-Path -LiteralPath $localBat) { Remove-Item -Force -LiteralPath $localBat -ErrorAction SilentlyContinue }
    }
    return $guestExe
}

function Invoke-Win7OracleCommand {
    param(
        [hashtable]$Cfg,
        [string]$GuestExe,
        [string[]]$OracleArgs
    )
    $vmrun = $Cfg.vmrun_exe
    $vmx = $Cfg.win7_vmx
    $gUser = $Cfg.win7_guest_user
    $gPass = $Cfg.win7_guest_password

    $allArgs = @("-T", "ws", "-gu", $gUser, "-gp", $gPass, "runProgramInGuest", $vmx, "-interactive", $GuestExe) + $OracleArgs
    $out = & $vmrun @allArgs 2>&1
    if ($LASTEXITCODE -ne 0) {
        $localLog = Join-Path $env:TEMP ("aero7_oracle_err_" + [guid]::NewGuid().ToString("N").Substring(0, 6) + ".log")
        & $vmrun -T ws -gu $gUser -gp $gPass CopyFileFromGuestToHost $vmx "C:\Windows\Temp\aero7_win7_oracle.log" $localLog 2>$null | Out-Null
        $tail = if (Test-Path -LiteralPath $localLog) { (Get-Content -LiteralPath $localLog | Select-Object -Last 15) -join "`n" } else { "" }
        if (Test-Path -LiteralPath $localLog) { Remove-Item -Force -LiteralPath $localLog -ErrorAction SilentlyContinue }
        throw "Win7 Oracle command failed (exit=$LASTEXITCODE): $($out -join ' ')`n$tail"
    }
}

function Copy-FromWin7Guest {
    param(
        [hashtable]$Cfg,
        [string]$GuestPath,
        [string]$HostPath
    )
    $parent = Split-Path -Parent $HostPath
    if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    if (Test-Path -LiteralPath $HostPath) { Remove-Item -Force -LiteralPath $HostPath }
    $out = & $Cfg.vmrun_exe -T ws -gu $Cfg.win7_guest_user -gp $Cfg.win7_guest_password CopyFileFromGuestToHost $Cfg.win7_vmx $GuestPath $HostPath 2>&1
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $HostPath)) {
        throw "vmrun CopyFileFromGuestToHost failed ($GuestPath -> $HostPath): $($out -join ' ')"
    }
}

function Invoke-AlmaMotionCapture {
    param(
        [hashtable]$Cfg,
        [string]$Scene,
        [string]$Extra,
        [string]$RoiSpec,
        [int]$DurationMs,
        [int]$TriggerDelayMs,
        [string]$DestDir
    )
    New-Item -ItemType Directory -Force -Path $DestDir | Out-Null
    $roiParts = $RoiSpec.Split(",") | ForEach-Object { [int]$_.Trim() }
    if ($roiParts.Count -ne 4) {
        throw "Invalid -Roi '$RoiSpec' (expected 'x,y,w,h')"
    }

    $tag = [guid]::NewGuid().ToString("N").Substring(0, 10)
    $remoteTar = "/tmp/aero7-alma-motion-$tag.tar"
    $motCfgJson = ([ordered]@{
        user             = $Cfg.desktop_user
        uid              = [string]$Cfg.desktop_uid
        scene            = $Scene
        extra            = $Extra
        roi              = @($roiParts[0], $roiParts[1], $roiParts[2], $roiParts[3])
        duration_ms      = $DurationMs
        trigger_delay_ms = $TriggerDelayMs
        tar_path         = $remoteTar
    } | ConvertTo-Json -Compress)
    $motCfgB64 = ConvertTo-Utf8Base64 -Text $motCfgJson

    $motPy = @'
import base64, fcntl, glob, json, os, pwd, shlex, shutil, struct, subprocess, sys, tarfile, tempfile, threading, time
from pathlib import Path

cfg = json.loads(base64.b64decode(os.environ["AERO7_MOT_CFG_B64"]).decode("utf-8"))
user = cfg["user"]
uid = str(cfg["uid"])
scene = cfg["scene"]
extra = (cfg.get("extra") or "").strip()
rx, ry, rw, rh = [int(v) for v in cfg["roi"]]
duration_ms = max(250, min(5000, int(cfg["duration_ms"])))
trigger_delay_ms = max(0, int(cfg["trigger_delay_ms"]))
tar_path = cfg["tar_path"]
home = Path(pwd.getpwnam(user).pw_dir)
runtime_dir = f"/run/user/{uid}"

env_pairs = [
    f"HOME={home}",
    f"PATH={home}/.local/bin:/usr/local/bin:/usr/bin:/bin",
    f"XDG_RUNTIME_DIR={runtime_dir}",
    f"DBUS_SESSION_BUS_ADDRESS=unix:path={runtime_dir}/bus",
    "GDK_BACKEND=wayland",
]
rt_path = Path(runtime_dir)
if rt_path.is_dir():
    for sock in sorted(rt_path.glob("wayland-*")):
        if not sock.name.endswith(".lock"):
            env_pairs.append(f"WAYLAND_DISPLAY={sock.name}")
            break

def open_uinput_kbd(keycodes):
    UI_SET_EVBIT, UI_SET_KEYBIT, UI_DEV_SETUP, UI_DEV_CREATE = 0x40045564, 0x40045565, 0x405C5503, 0x5501
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    fcntl.ioctl(fd, UI_SET_EVBIT, 1)
    for kc in range(1, 128):
        fcntl.ioctl(fd, UI_SET_KEYBIT, kc)
    for kc in sorted(set(keycodes)):
        if kc >= 128:
            fcntl.ioctl(fd, UI_SET_KEYBIT, kc)
    fcntl.ioctl(fd, UI_DEV_SETUP, struct.pack("<HHHH80sI", 0x03, 0x1234, 0x5678, 1, b"aero7-motion-kbd", 0))
    fcntl.ioctl(fd, UI_DEV_CREATE)
    time.sleep(0.32)
    return fd

def emit_uinput_chord(fd, keycodes, hold_sec=0.06):
    EV_SYN, EV_KEY, SYN_REPORT = 0, 1, 0
    def emit(t, c, v):
        os.write(fd, struct.pack("<qqHHi", 0, 0, t, c, v))
    for kc in keycodes:
        emit(EV_KEY, kc, 1); emit(EV_SYN, SYN_REPORT, 0); time.sleep(0.02)
    time.sleep(hold_sec)
    for kc in reversed(keycodes):
        emit(EV_KEY, kc, 0); emit(EV_SYN, SYN_REPORT, 0); time.sleep(0.02)

def close_uinput_dev(fd):
    if fd is None:
        return
    try:
        time.sleep(0.08)
        fcntl.ioctl(fd, 0x5502)
    finally:
        os.close(fd)

def send_uinput_pointer(x, y, mode="click", x2=None, y2=None, max_x=2560, max_y=1440):
    UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_ABSBIT, UI_SET_PROPBIT = 0x40045564, 0x40045565, 0x40045567, 0x4004556E
    UI_ABS_SETUP, UI_DEV_SETUP, UI_DEV_CREATE, UI_DEV_DESTROY = 0x401C5504, 0x405C5503, 0x5501, 0x5502
    EV_SYN, EV_KEY, EV_ABS, SYN_REPORT = 0, 1, 3, 0
    BTN_LEFT, BTN_RIGHT, ABS_X, ABS_Y, INPUT_PROP_DIRECT = 0x110, 0x111, 0x00, 0x01, 0x01
    cx = max(0, min(max_x - 1, int(x)))
    cy = max(0, min(max_y - 1, int(y)))
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    try:
        fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY); fcntl.ioctl(fd, UI_SET_EVBIT, EV_ABS)
        fcntl.ioctl(fd, UI_SET_KEYBIT, BTN_LEFT); fcntl.ioctl(fd, UI_SET_KEYBIT, BTN_RIGHT)
        fcntl.ioctl(fd, UI_SET_ABSBIT, ABS_X); fcntl.ioctl(fd, UI_SET_ABSBIT, ABS_Y)
        fcntl.ioctl(fd, UI_SET_PROPBIT, INPUT_PROP_DIRECT)
        fcntl.ioctl(fd, UI_ABS_SETUP, struct.pack("<Hxxiiiiii", ABS_X, 0, 0, max_x - 1, 0, 0, 0))
        fcntl.ioctl(fd, UI_ABS_SETUP, struct.pack("<Hxxiiiiii", ABS_Y, 0, 0, max_y - 1, 0, 0, 0))
        fcntl.ioctl(fd, UI_DEV_SETUP, struct.pack("<HHHH80sI", 0x03, 0x1234, 0x5679, 1, b"aero7-motion-ptr", 0))
        fcntl.ioctl(fd, UI_DEV_CREATE)
        time.sleep(0.28)
        def emit(t, c, v):
            os.write(fd, struct.pack("<qqHHi", 0, 0, t, c, v))
        emit(EV_ABS, ABS_X, cx); emit(EV_ABS, ABS_Y, cy); emit(EV_SYN, SYN_REPORT, 0)
        if mode in ("click", "rclick"):
            btn = BTN_RIGHT if mode == "rclick" else BTN_LEFT
            time.sleep(0.03)
            emit(EV_KEY, btn, 1); emit(EV_SYN, SYN_REPORT, 0); time.sleep(0.05)
            emit(EV_KEY, btn, 0); emit(EV_SYN, SYN_REPORT, 0)
        elif mode == "drag" and x2 is not None and y2 is not None:
            tx, ty = max(0, min(max_x - 1, int(x2))), max(0, min(max_y - 1, int(y2)))
            time.sleep(0.03)
            emit(EV_KEY, BTN_LEFT, 1); emit(EV_SYN, SYN_REPORT, 0); time.sleep(0.04)
            steps = 16
            for i in range(1, steps + 1):
                nx = int(round(cx + (tx - cx) * i / steps))
                ny = int(round(cy + (ty - cy) * i / steps))
                emit(EV_ABS, ABS_X, nx); emit(EV_ABS, ABS_Y, ny); emit(EV_SYN, SYN_REPORT, 0)
                time.sleep(0.018)
            emit(EV_KEY, BTN_LEFT, 0); emit(EV_SYN, SYN_REPORT, 0)
        time.sleep(0.08)
        fcntl.ioctl(fd, UI_DEV_DESTROY)
    finally:
        os.close(fd)

KEY_ESC, KEY_TAB, KEY_LEFTMETA, KEY_LEFTALT, KEY_SPACE = 1, 15, 125, 56, 57
KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT, KEY_D, KEY_P = 103, 108, 105, 106, 32, 25
CHORD_SCENES = {
    "start-menu": ([KEY_LEFTMETA], 0.06),
    "flip3d": ([KEY_LEFTMETA, KEY_TAB], 0.06),
    "alt-tab": ([KEY_LEFTALT, KEY_TAB], 0.45),
    "win-d": ([KEY_LEFTMETA, KEY_D], 0.06),
    "win-space": ([KEY_LEFTMETA, KEY_SPACE], 0.45),
    "win-p": ([KEY_LEFTMETA, KEY_P], 0.06),
    "win-up": ([KEY_LEFTMETA, KEY_UP], 0.06),
    "win-down": ([KEY_LEFTMETA, KEY_DOWN], 0.06),
    "win-left": ([KEY_LEFTMETA, KEY_LEFT], 0.06),
    "win-right": ([KEY_LEFTMETA, KEY_RIGHT], 0.06),
}

def fire_scene(kbd_fd=None):
    if scene == "none":
        return
    elif scene in CHORD_SCENES:
        codes, hold = CHORD_SCENES[scene]
        emit_uinput_chord(kbd_fd, codes, hold_sec=hold)
    elif scene in ("click", "rclick", "hover"):
        pts = extra.split()
        if len(pts) >= 2:
            send_uinput_pointer(int(pts[0]), int(pts[1]), mode=scene)
    elif scene == "drag":
        pts = extra.split()
        if len(pts) >= 4:
            send_uinput_pointer(int(pts[0]), int(pts[1]), mode="drag", x2=int(pts[2]), y2=int(pts[3]))
    else:
        app_map = {
            "explorer": ["aero7-explorer"],
            "control-panel": ["aero7-control-panel"],
            "taskmgr": ["aero7-taskmgr"],
            "shutdown": ["aero7-shutdown", "--dry-run"],
            "snipping": ["aero7-snipping"],
            "calc": ["aero7-calc"],
            "notepad": ["aero7-notepad"],
            "photoviewer": ["aero7-photoviewer"],
            "run": ["aero7-run"],
            "gadgets": ["aero7-gadgets"],
        }
        if scene in app_map:
            argv = list(app_map[scene])
            if extra:
                argv.extend(shlex.split(extra))
            local_bin = home / ".local" / "bin" / argv[0]
            if local_bin.is_file():
                argv[0] = str(local_bin)
            subprocess.Popen(["runuser", "-u", user, "--", "env", *env_pairs, *argv],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

card = None
for st in sorted(glob.glob("/sys/class/drm/card*-*/status")):
    try:
        if open(st, "r", encoding="utf-8").read().strip() == "connected":
            cand = f"/dev/dri/{os.path.basename(os.path.dirname(st)).split('-', 1)[0]}"
            if os.path.exists(cand):
                card = cand
                break
    except OSError:
        pass
if not card:
    cards = sorted(glob.glob("/dev/dri/card*"))
    card = cards[0] if cards else "/dev/dri/card0"

work_dir = Path(tempfile.mkdtemp(prefix="aero7-mot-"))
try:
    fps = 60
    dur_s = f"{duration_ms / 1000.0:.3f}"
    crop_f = f"crop={rw}:{rh}:{rx}:{ry}"
    out_pat = str(work_dir / "frame_%04d.png")
    attempts = [
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-init_hw_device", "vulkan",
            "-framerate", str(fps), "-device", card, "-f", "kmsgrab", "-i", "-",
            "-t", dur_s, "-vf", f"hwmap=derive_device=vulkan,hwdownload,format=bgr0,{crop_f}",
            "-start_number", "0", "-y", out_pat,
        ],
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-framerate", str(fps), "-device", card, "-f", "kmsgrab", "-i", "-",
            "-t", dur_s, "-vf", f"hwdownload,format=bgr0,{crop_f}",
            "-start_number", "0", "-y", out_pat,
        ],
    ]

    actual_trig = [-1.0]
    t0 = [0.0]
    ok = False
    last_err = ""
    for cmd in attempts:
        for old in work_dir.glob("frame_*.png"):
            old.unlink(missing_ok=True)
        kbd_fd = open_uinput_kbd(CHORD_SCENES[scene][0]) if scene in CHORD_SCENES else None
        try:
            t0[0] = time.monotonic()
            def _delayed_fire():
                # Wait until ffmpeg finishes Vulkan/KMS init and writes frame_0000.png
                f0 = work_dir / "frame_0000.png"
                deadline = time.monotonic() + 2.5
                while not f0.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                t0[0] = time.monotonic()
                wait_s = max(0.0, trigger_delay_ms / 1000.0)
                if wait_s > 0:
                    time.sleep(wait_s)
                actual_trig[0] = round((time.monotonic() - t0[0]) * 1000.0, 2)
                fire_scene(kbd_fd=kbd_fd)
            th = threading.Thread(target=_delayed_fire, daemon=True)
            th.start()
            res = subprocess.run(cmd, capture_output=True, text=True)
            th.join(timeout=2.0)
        finally:
            close_uinput_dev(kbd_fd)
        frames = sorted(work_dir.glob("frame_*.png"))
        if res.returncode == 0 and len(frames) >= 2:
            ok = True
            break
        last_err = res.stderr or f"ffmpeg rc={res.returncode}, frames={len(frames)}"
    if not ok:
        sys.stderr.write(last_err + "\n")
        sys.exit(1)

    frames = sorted(work_dir.glob("frame_*.png"))
    step_ms = duration_ms / max(1, len(frames))
    frame_entries = []
    for idx, fp in enumerate(frames):
        frame_entries.append({"index": idx, "file": fp.name, "t_ms": round(idx * step_ms, 2)})

    manifest = {
        "host": "alma",
        "scene": scene,
        "roi": {"x": rx, "y": ry, "w": rw, "h": rh},
        "duration_ms": duration_ms,
        "trigger_delay_ms": trigger_delay_ms,
        "actual_trigger_ms": actual_trig[0] if actual_trig[0] >= 0 else float(trigger_delay_ms),
        "frame_count": len(frames),
        "measured_fps": round(len(frames) * 1000.0 / duration_ms, 2),
        "frames": frame_entries,
    }
    (work_dir / "motion_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    with tarfile.open(tar_path, "w") as tf:
        for fp in sorted(work_dir.iterdir()):
            tf.add(fp, arcname=fp.name)
    print(f"[Aero7-Motion] alma (kmsgrab) captured {len(frames)} frames (~{manifest['measured_fps']} fps) -> {tar_path}")
finally:
    shutil.rmtree(work_dir, ignore_errors=True)
'@

    $localTar = Join-Path $env:TEMP "aero7-alma-motion-$tag.tar"
    try {
        Invoke-RemotePython -Cfg $Cfg -EnvPrefix "AERO7_MOT_CFG_B64=$motCfgB64" -PythonCode $motPy | Out-Host
        Invoke-RemoteScpDownload -Cfg $Cfg -RemotePath $remoteTar -LocalPath $localTar | Out-Null
        Expand-TarArchive -TarPath $localTar -DestDir $DestDir
    } finally {
        try { Invoke-RemoteSsh -Cfg $Cfg -RemoteCmd "rm -f $remoteTar" | Out-Null } catch {}
        if (Test-Path -LiteralPath $localTar) { Remove-Item -Force -LiteralPath $localTar -ErrorAction SilentlyContinue }
    }
    return (Join-Path $DestDir "motion_manifest.json")
}

function Invoke-RemoteUiScene {
    param(
        [hashtable]$Cfg,
        [string]$Scene,
        [string]$Extra = "",
        [int]$SettleMs = 1400
    )
    if (-not $Scene -or $Scene -eq "none") { return }

    $uiCfgJson = ([ordered]@{
        user  = $Cfg.desktop_user
        uid   = [string]$Cfg.desktop_uid
        scene = $Scene
        extra = $Extra
    } | ConvertTo-Json -Compress)
    $uiCfgB64 = ConvertTo-Utf8Base64 -Text $uiCfgJson

    $uiPy = @'
import base64, fcntl, json, os, pwd, shlex, struct, subprocess, sys, time
from pathlib import Path

cfg = json.loads(base64.b64decode(os.environ["AERO7_UI_CFG_B64"]).decode("utf-8"))
user = cfg["user"]
uid = str(cfg["uid"])
scene = cfg["scene"]
extra = (cfg.get("extra") or "").strip()
home = Path(pwd.getpwnam(user).pw_dir)
runtime_dir = f"/run/user/{uid}"

env_pairs = [
    f"HOME={home}",
    f"PATH={home}/.local/bin:/usr/local/bin:/usr/bin:/bin",
    f"XDG_RUNTIME_DIR={runtime_dir}",
    f"DBUS_SESSION_BUS_ADDRESS=unix:path={runtime_dir}/bus",
    "GDK_BACKEND=wayland",
]
rt_path = Path(runtime_dir)
if rt_path.is_dir():
    for sock in sorted(rt_path.glob("wayland-*")):
        if not sock.name.endswith(".lock"):
            env_pairs.append(f"WAYLAND_DISPLAY={sock.name}")
            break

def send_uinput_chord(keycodes, hold_sec=0.06):
    """Inject a clean kernel keyboard chord via /dev/uinput (stdlib only, Wayland native)."""
    UI_SET_EVBIT = 0x40045564
    UI_SET_KEYBIT = 0x40045565
    UI_DEV_SETUP = 0x405C5503
    UI_DEV_CREATE = 0x5501
    UI_DEV_DESTROY = 0x5502
    EV_SYN, EV_KEY, SYN_REPORT = 0, 1, 0

    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    try:
        fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
        # Advertise full standard keyboard key range (1..127) so udev/libinput always marks ID_INPUT_KEYBOARD=1
        for kc in range(1, 128):
            fcntl.ioctl(fd, UI_SET_KEYBIT, kc)
        for kc in sorted(set(keycodes)):
            if kc >= 128:
                fcntl.ioctl(fd, UI_SET_KEYBIT, kc)
        # struct uinput_setup { input_id (HHHH); char name[80]; __u32 ff_effects_max; }
        setup = struct.pack("<HHHH80sI", 0x03, 0x1234, 0x5678, 1, b"aero7-remote-kbd", 0)
        fcntl.ioctl(fd, UI_DEV_SETUP, setup)
        fcntl.ioctl(fd, UI_DEV_CREATE)
        time.sleep(0.28)

        def emit(ev_type, code, value):
            os.write(fd, struct.pack("<qqHHi", 0, 0, ev_type, code, value))

        for kc in keycodes:
            emit(EV_KEY, kc, 1)
            emit(EV_SYN, SYN_REPORT, 0)
            time.sleep(0.025)
        time.sleep(hold_sec)
        for kc in reversed(keycodes):
            emit(EV_KEY, kc, 0)
            emit(EV_SYN, SYN_REPORT, 0)
            time.sleep(0.025)
        time.sleep(0.15)
        fcntl.ioctl(fd, UI_DEV_DESTROY)
    finally:
        os.close(fd)

def send_uinput_pointer(x, y, mode="click", x2=None, y2=None, max_x=2560, max_y=1440):
    """Inject a pixel-exact absolute mouse click/rclick/hover/drag via /dev/uinput (Wayland native)."""
    UI_SET_EVBIT = 0x40045564
    UI_SET_KEYBIT = 0x40045565
    UI_SET_ABSBIT = 0x40045567
    UI_SET_PROPBIT = 0x4004556E
    UI_ABS_SETUP = 0x401C5504
    UI_DEV_SETUP = 0x405C5503
    UI_DEV_CREATE = 0x5501
    UI_DEV_DESTROY = 0x5502
    EV_SYN, EV_KEY, EV_ABS, SYN_REPORT = 0, 1, 3, 0
    BTN_LEFT, BTN_RIGHT, ABS_X, ABS_Y = 0x110, 0x111, 0x00, 0x01
    INPUT_PROP_DIRECT = 0x01

    cx = max(0, min(max_x - 1, int(x)))
    cy = max(0, min(max_y - 1, int(y)))

    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    try:
        fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
        fcntl.ioctl(fd, UI_SET_EVBIT, EV_ABS)
        fcntl.ioctl(fd, UI_SET_KEYBIT, BTN_LEFT)
        fcntl.ioctl(fd, UI_SET_KEYBIT, BTN_RIGHT)
        fcntl.ioctl(fd, UI_SET_ABSBIT, ABS_X)
        fcntl.ioctl(fd, UI_SET_ABSBIT, ABS_Y)
        fcntl.ioctl(fd, UI_SET_PROPBIT, INPUT_PROP_DIRECT)
        fcntl.ioctl(fd, UI_ABS_SETUP, struct.pack("<Hxxiiiiii", ABS_X, 0, 0, max_x - 1, 0, 0, 0))
        fcntl.ioctl(fd, UI_ABS_SETUP, struct.pack("<Hxxiiiiii", ABS_Y, 0, 0, max_y - 1, 0, 0, 0))
        setup = struct.pack("<HHHH80sI", 0x03, 0x1234, 0x5679, 1, b"aero7-remote-pointer", 0)
        fcntl.ioctl(fd, UI_DEV_SETUP, setup)
        fcntl.ioctl(fd, UI_DEV_CREATE)
        time.sleep(0.28)

        def emit(ev_type, code, value):
            os.write(fd, struct.pack("<qqHHi", 0, 0, ev_type, code, value))

        emit(EV_ABS, ABS_X, cx)
        emit(EV_ABS, ABS_Y, cy)
        emit(EV_SYN, SYN_REPORT, 0)
        if mode in ("click", "rclick"):
            btn = BTN_RIGHT if mode == "rclick" else BTN_LEFT
            time.sleep(0.05)
            emit(EV_KEY, btn, 1)
            emit(EV_SYN, SYN_REPORT, 0)
            time.sleep(0.06)
            emit(EV_KEY, btn, 0)
            emit(EV_SYN, SYN_REPORT, 0)
        elif mode == "drag" and x2 is not None and y2 is not None:
            tx = max(0, min(max_x - 1, int(x2)))
            ty = max(0, min(max_y - 1, int(y2)))
            time.sleep(0.05)
            emit(EV_KEY, BTN_LEFT, 1)
            emit(EV_SYN, SYN_REPORT, 0)
            time.sleep(0.05)
            steps = 18
            for i in range(1, steps + 1):
                nx = int(round(cx + (tx - cx) * i / steps))
                ny = int(round(cy + (ty - cy) * i / steps))
                emit(EV_ABS, ABS_X, nx)
                emit(EV_ABS, ABS_Y, ny)
                emit(EV_SYN, SYN_REPORT, 0)
                time.sleep(0.02)
            emit(EV_KEY, BTN_LEFT, 0)
            emit(EV_SYN, SYN_REPORT, 0)
        time.sleep(0.15)
        fcntl.ioctl(fd, UI_DEV_DESTROY)
    finally:
        os.close(fd)

def send_uinput_click(x, y, max_x=2560, max_y=1440):
    send_uinput_pointer(x, y, mode="click", max_x=max_x, max_y=max_y)

def close_aero7_apps():
    patterns = [
        "aero7_explorer.py",
        "aero7_control_panel.py",
        "aero7_taskmgr.py",
        "aero7_shutdown.py",
        "aero7_snipping.py",
        "aero7_calc.py",
        "aero7_notepad.py",
        "aero7_photoviewer.py",
        "aero7_run.py",
        "aero7_gadgets.py",
    ]
    for pat in patterns:
        subprocess.run(["pkill", "-u", user, "-f", pat], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def launch_detached(argv):
    exe = argv[0]
    local_bin = home / ".local" / "bin" / exe
    if not exe.startswith("/") and local_bin.is_file():
        argv = [str(local_bin)] + list(argv[1:])
    cmd = ["runuser", "-u", user, "--", "env", *env_pairs, *argv]
    subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )

KEY_ESC = 1
KEY_TAB = 15
KEY_P = 25
KEY_D = 32
KEY_LEFTALT = 56
KEY_SPACE = 57
KEY_UP = 103
KEY_LEFT = 105
KEY_RIGHT = 106
KEY_DOWN = 108
KEY_LEFTMETA = 125

APP_CMDS = {
    "explorer": ["aero7-explorer"],
    "control-panel": ["aero7-control-panel"],
    "taskmgr": ["aero7-taskmgr"],
    "shutdown": ["aero7-shutdown", "--dry-run"],
    "snipping": ["aero7-snipping"],
    "calc": ["aero7-calc"],
    "notepad": ["aero7-notepad"],
    "photoviewer": ["aero7-photoviewer"],
    "run": ["aero7-run"],
    "gadgets": ["aero7-gadgets"],
    "prefs": ["gnome-extensions", "prefs", "aero7-glass@aero7-theme"],
}

if scene == "close-apps":
    close_aero7_apps()
    print("[Aero7-UI] Closed running Aero7 native apps")
elif scene == "desktop":
    send_uinput_click(1800, 720)
    send_uinput_chord([KEY_ESC])
    close_aero7_apps()
    print("[Aero7-UI] Cleared desktop (dismissed popups + closed Aero7 apps)")
elif scene == "esc":
    send_uinput_click(1800, 720)
    send_uinput_chord([KEY_ESC])
    print("[Aero7-UI] Dismissed active overlay (click + KEY_ESC)")
elif scene in ("click", "rclick", "hover"):
    parts = extra.split()
    if len(parts) < 2:
        print(f"[ERROR] -UiScene {scene} requires -ExtraArgs 'X Y' (e.g. '26 1415')", file=sys.stderr)
        sys.exit(1)
    cx, cy = int(parts[0]), int(parts[1])
    max_x = int(parts[2]) if len(parts) >= 3 else 2560
    max_y = int(parts[3]) if len(parts) >= 4 else 1440
    send_uinput_pointer(cx, cy, mode=scene, max_x=max_x, max_y=max_y)
    print(f"[Aero7-UI] Pointer {scene} ({cx}, {cy}) on {max_x}x{max_y}")
elif scene == "drag":
    parts = extra.split()
    if len(parts) < 4:
        print("[ERROR] -UiScene drag requires -ExtraArgs 'X1 Y1 X2 Y2'", file=sys.stderr)
        sys.exit(1)
    send_uinput_pointer(int(parts[0]), int(parts[1]), mode="drag", x2=int(parts[2]), y2=int(parts[3]))
    print(f"[Aero7-UI] Dragged ({parts[0]}, {parts[1]}) -> ({parts[2]}, {parts[3]})")
elif scene == "start-menu":
    send_uinput_chord([KEY_LEFTMETA])
    print("[Aero7-UI] Triggered Start Menu (KEY_LEFTMETA)")
elif scene == "flip3d":
    send_uinput_chord([KEY_LEFTMETA, KEY_TAB])
    print("[Aero7-UI] Triggered Flip 3D (Super+Tab)")
elif scene == "alt-tab":
    send_uinput_chord([KEY_LEFTALT, KEY_TAB], hold_sec=0.35)
    print("[Aero7-UI] Triggered Alt+Tab")
elif scene == "win-d":
    send_uinput_chord([KEY_LEFTMETA, KEY_D])
    print("[Aero7-UI] Triggered Super+D")
elif scene == "win-space":
    send_uinput_chord([KEY_LEFTMETA, KEY_SPACE], hold_sec=0.35)
    print("[Aero7-UI] Triggered Super+Space")
elif scene == "win-p":
    send_uinput_chord([KEY_LEFTMETA, KEY_P])
    print("[Aero7-UI] Triggered Super+P")
elif scene == "win-up":
    send_uinput_chord([KEY_LEFTMETA, KEY_UP])
    print("[Aero7-UI] Triggered Super+Up")
elif scene == "win-down":
    send_uinput_chord([KEY_LEFTMETA, KEY_DOWN])
    print("[Aero7-UI] Triggered Super+Down")
elif scene == "win-left":
    send_uinput_chord([KEY_LEFTMETA, KEY_LEFT])
    print("[Aero7-UI] Triggered Super+Left")
elif scene == "win-right":
    send_uinput_chord([KEY_LEFTMETA, KEY_RIGHT])
    print("[Aero7-UI] Triggered Super+Right")
elif scene in APP_CMDS:
    argv = list(APP_CMDS[scene])
    if extra:
        argv.extend(shlex.split(extra))
    launch_detached(argv)
    print(f"[Aero7-UI] Launched detached Wayland UI: {' '.join(argv)}")
else:
    print(f"[ERROR] Unknown UiScene: {scene}", file=sys.stderr)
    sys.exit(1)
'@
    Invoke-RemotePython -Cfg $Cfg -EnvPrefix "AERO7_UI_CFG_B64=$uiCfgB64" -PythonCode $uiPy
    if ($SettleMs -gt 0) {
        Start-Sleep -Milliseconds $SettleMs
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
        Invoke-IncrementalSync -Cfg $cfg -TargetName $Target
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
        $smokePy = @'
import os, subprocess, sys
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

print("GTK4 OK:", Gtk.get_major_version(), Gtk.get_minor_version(), Gtk.get_micro_version())
env = dict(os.environ, LC_ALL="C")
proc = subprocess.run(
    ["gnome-extensions", "info", "aero7-glass@aero7-theme"],
    capture_output=True,
    text=True,
    env=env,
)
if proc.returncode != 0:
    print("EXTENSION INFO FAILED:", (proc.stderr or proc.stdout).strip(), file=sys.stderr)
    sys.exit(proc.returncode)
for line in proc.stdout.splitlines():
    if any(k in line for k in ("State", "Enabled", "Version", "Error")):
        print(line.strip())
'@
        Invoke-RemotePython -Cfg $cfg -RunnerPrefix $runUserPrefix -PythonCode $smokePy
    }

    "verify" {
        $verifySince = if ($PSBoundParameters.ContainsKey("Since")) { $Since } else { "5 min ago" }
        $verifyCfgJson = ([ordered]@{
            user  = $u
            uid   = [string]$uid
            since = $verifySince
        } | ConvertTo-Json -Compress)
        $verifyCfgB64 = ConvertTo-Utf8Base64 -Text $verifyCfgJson
        $verifyPy = @'
import base64, json, os, pwd, re, shutil, subprocess, sys
from pathlib import Path

cfg = json.loads(base64.b64decode(os.environ["AERO7_VERIFY_CFG_B64"]).decode("utf-8"))
user = cfg["user"]
uid = str(cfg["uid"])
since = cfg["since"]
home = Path(pwd.getpwnam(user).pw_dir)
runtime_dir = f"/run/user/{uid}"

env_pairs = [
    f"XDG_RUNTIME_DIR={runtime_dir}",
    f"DBUS_SESSION_BUS_ADDRESS=unix:path={runtime_dir}/bus",
    "LC_ALL=C",
]
rt_path = Path(runtime_dir)
if rt_path.is_dir():
    for sock in sorted(rt_path.glob("wayland-*")):
        if not sock.name.endswith(".lock"):
            env_pairs.append(f"WAYLAND_DISPLAY={sock.name}")
            break

def run_as_user(argv):
    if os.geteuid() == 0 and pwd.getpwuid(0).pw_name != user:
        cmd = ["runuser", "-u", user, "--", "env", *env_pairs, *argv]
        return subprocess.run(cmd, capture_output=True, text=True)
    env = dict(os.environ)
    for kv in env_pairs:
        k, v = kv.split("=", 1)
        env[k] = v
    return subprocess.run(argv, capture_output=True, text=True, env=env)

fails = 0
print(f"=== Aero7 Remote Verify (user={user}, uid={uid}, since='{since}') ===")

# 1. GTK4 / Explorer / ControlPanel / Shared Chrome CSS zero parse errors
required_css = [
    home / ".config" / "gtk-4.0" / "gtk.css",
    home / ".themes" / "Aero7-Glass" / "gtk-4.0" / "gtk.css",
    home / ".local" / "share" / "aero7-explorer" / "explorer.css",
    home / ".local" / "share" / "aero7-apps" / "controlpanel" / "controlpanel.css",
    home / ".local" / "share" / "aero7-apps" / "controlpanel" / "controlpanel_dialogs.css",
    home / ".local" / "share" / "aero7-apps" / "common" / "aero7_tokens.css",
    home / ".local" / "share" / "aero7-apps" / "common" / "aero7_chrome.css",
]
optional_css = [
    home / ".local" / "share" / "aero7-taskmgr" / "taskmgr.css",
    home / ".local" / "share" / "aero7-apps" / "photoviewer" / "photoviewer.css",
    home / ".local" / "share" / "aero7-apps" / "calc" / "calc.css",
    home / ".local" / "share" / "aero7-apps" / "notepad" / "notepad.css",
    home / ".local" / "share" / "aero7-apps" / "run" / "run.css",
    home / ".local" / "share" / "aero7-apps" / "snipping" / "snipping.css",
    home / ".local" / "share" / "aero7-apps" / "gadgets" / "gadgets.css",
    home / ".local" / "share" / "aero7-apps" / "shutdown" / "shutdown.css",
    home / ".local" / "share" / "aero7-apps" / "cmd" / "cmd.css",
]
css_targets = [str(p) for p in required_css] + [str(p) for p in optional_css if p.is_file()]
css_checker = (
    "import json, sys\n"
    "from pathlib import Path\n"
    "import gi\n"
    "gi.require_version('Gtk', '4.0')\n"
    "from gi.repository import Gtk\n"
    "Gtk.init_check()\n"
    "report = []\n"
    "for raw in sys.argv[1:]:\n"
    "    p = Path(raw)\n"
    "    if not p.is_file():\n"
    "        report.append({'path': raw, 'missing': True, 'errors': ['file not found'], 'warnings': []})\n"
    "        continue\n"
    "    errs, warns = [], []\n"
    "    prov = Gtk.CssProvider()\n"
    "    def on_err(_p, sec, gerr, _e=errs, _w=warns):\n"
    "        loc = sec.to_string() if sec else '?'\n"
    "        dom = getattr(gerr, 'domain', '')\n"
    "        msg = f'{loc}: {gerr.message}'\n"
    "        if 'warning' in str(dom):\n"
    "            _w.append(msg)\n"
    "        else:\n"
    "            _e.append(msg)\n"
    "    prov.connect('parsing-error', on_err)\n"
    "    prov.load_from_path(str(p))\n"
    "    report.append({'path': raw, 'missing': False, 'errors': errs, 'warnings': warns})\n"
    "print(json.dumps(report))\n"
)
css_proc = run_as_user(["python3", "-c", css_checker, *css_targets])
if css_proc.returncode != 0:
    fails += 1
    print(f"[FAIL] CSS check runner crashed: {(css_proc.stderr or css_proc.stdout).strip()}")
else:
    lines = [ln for ln in css_proc.stdout.splitlines() if ln.strip().startswith("[")]
    if not lines:
        fails += 1
        print(f"[FAIL] CSS check produced invalid output: {css_proc.stdout.strip()} {css_proc.stderr.strip()}")
    else:
        results = json.loads(lines[-1])
        css_err_total = 0
        css_warn_total = 0
        for item in results:
            css_err_total += len(item["errors"])
            css_warn_total += len(item["warnings"])
            if item["errors"]:
                print(f"  [CSS ERROR] {item['path']}: {item['errors'][:5]}")
        if css_err_total == 0:
            print(f"[PASS] GTK4 CSS validation ({len(results)} files, 0 parse errors, {css_warn_total} warnings)")
        else:
            fails += 1
            print(f"[FAIL] GTK4 CSS validation ({css_err_total} parse errors across {len(results)} files)")

# 2. Core application module imports (isolated subprocess per app avoids i18n module collisions)
app_modules = [
    ("common/aero7_window", home / ".local/share/aero7-apps/common", "aero7_window"),
    ("common/aero7_nav_bar", home / ".local/share/aero7-apps/common", "aero7_nav_bar"),
    ("common/aero7_pixbuf", home / ".local/share/aero7-apps/common", "aero7_pixbuf"),
    ("explorer", home / ".local/share/aero7-explorer", "aero7_explorer"),
    ("taskmgr", home / ".local/share/aero7-taskmgr", "aero7_taskmgr"),
    ("controlpanel", home / ".local/share/aero7-apps/controlpanel", "aero7_control_panel"),
    ("controlpanel/pages_personalize", home / ".local/share/aero7-apps/controlpanel", "pages_personalize"),
    ("controlpanel/pages_hardware", home / ".local/share/aero7-apps/controlpanel", "pages_hardware"),
    ("photoviewer", home / ".local/share/aero7-apps/photoviewer", "aero7_photoviewer"),
    ("calc", home / ".local/share/aero7-apps/calc", "aero7_calc"),
    ("notepad", home / ".local/share/aero7-apps/notepad", "aero7_notepad"),
    ("run", home / ".local/share/aero7-apps/run", "aero7_run"),
    ("snipping", home / ".local/share/aero7-apps/snipping", "aero7_snipping"),
    ("gadgets", home / ".local/share/aero7-apps/gadgets", "aero7_gadgets"),
    ("shutdown", home / ".local/share/aero7-apps/shutdown", "aero7_shutdown"),
    ("cmd", home / ".local/share/aero7-apps/cmd", "aero7_cmd"),
]
apps_root = str(home / ".local/share/aero7-apps")
common_root = str(home / ".local/share/aero7-apps/common")
import_failures = []
for label, mod_dir, mod_name in app_modules:
    imp_code = (
        "import importlib, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "sys.path.insert(0, sys.argv[3])\n"
        "importlib.import_module(sys.argv[4])\n"
    )
    res = run_as_user(["python3", "-c", imp_code, common_root, apps_root, str(mod_dir), mod_name])
    if res.returncode != 0:
        err_msg = (res.stderr or res.stdout).strip().splitlines()
        tail = err_msg[-1] if err_msg else f"exit={res.returncode}"
        import_failures.append(f"{label} ({mod_name}): {tail}")
if not import_failures:
    print(f"[PASS] Core app module imports ({len(app_modules)}/{len(app_modules)} OK)")
else:
    fails += 1
    print(f"[FAIL] Core app module imports ({len(import_failures)} failed):")
    for msg in import_failures:
        print(f"  - {msg}")

# 3. Fonts, Sounds, Avatars & Cursors counts
font_dir = home / ".local/share/fonts/aero7-win7"
font_files = [p for p in font_dir.glob("*") if p.is_file() and p.suffix.lower() in (".ttf", ".otf", ".ttc")] if font_dir.is_dir() else []
sound_dir = home / ".local/share/sounds/Aero7-Sounds"
sound_wavs = list((sound_dir / "stereo").glob("*.wav")) if (sound_dir / "stereo").is_dir() else []
sound_theme_ok = (sound_dir / "index.theme").is_file() and len(sound_wavs) >= 29
avatar_dir = home / ".local/share/aero7-avatars"
avatar_files = [p for p in avatar_dir.glob("*") if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".svg")] if avatar_dir.is_dir() else []
cursor_dir = home / ".local/share/icons/Aero7-Cursors/cursors"
cursor_files = [p for p in cursor_dir.iterdir() if p.is_file()] if cursor_dir.is_dir() else []

asset_errs = []
if not sound_theme_ok:
    asset_errs.append(f"sounds incomplete (index.theme={(sound_dir / 'index.theme').is_file()}, wavs={len(sound_wavs)})")
if len(avatar_files) < 8:
    asset_errs.append(f"avatars < 8 (found {len(avatar_files)})")
if len(cursor_files) < 15:
    asset_errs.append(f"cursors < 15 (found {len(cursor_files)})")
segoe = (font_dir / "segoeui.ttf").is_file()
asset_summary = f"fonts={len(font_files)} (segoeui={'yes' if segoe else 'no'}), sounds={len(sound_wavs)}, avatars={len(avatar_files)}, cursors={len(cursor_files)}"
if not asset_errs:
    print(f"[PASS] Installed assets ({asset_summary})")
else:
    fails += 1
    print(f"[FAIL] Installed assets ({asset_summary}): {'; '.join(asset_errs)}")

# 4. gnome-extensions info state
ext_proc = run_as_user(["gnome-extensions", "info", "aero7-glass@aero7-theme"])
if ext_proc.returncode != 0:
    fails += 1
    print(f"[FAIL] gnome-extensions info failed: {(ext_proc.stderr or ext_proc.stdout).strip()}")
else:
    info = {}
    for ln in ext_proc.stdout.splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            info[k.strip().lower()] = v.strip()
    state = info.get("state", "")
    enabled = info.get("enabled", "")
    ext_err = info.get("error", "")
    state_ok = (state.upper() in ("ACTIVE", "ENABLED") or enabled.lower() in ("yes", "true")) and state.upper() != "ERROR" and not ext_err
    if state_ok:
        print(f"[PASS] Extension status (State={state or 'N/A'}, Enabled={enabled or 'N/A'}, Version={info.get('version', 'N/A')})")
    else:
        fails += 1
        print(f"[FAIL] Extension status unhealthy (State={state}, Enabled={enabled}, Error={ext_err})")

# 5. journalctl zero new JS ERROR in recent window
if shutil.which("journalctl"):
    jproc = subprocess.run(
        ["journalctl", f"_UID={uid}", "--since", since, "--no-pager"],
        capture_output=True,
        text=True,
        env=dict(os.environ, LC_ALL="C"),
    )
    if jproc.returncode != 0:
        fails += 1
        print(f"[FAIL] journalctl query failed: {(jproc.stderr or jproc.stdout).strip()}")
    else:
        js_errs = [ln for ln in jproc.stdout.splitlines() if re.search(r"\bJS ERROR\b", ln)]
        if not js_errs:
            print(f"[PASS] journalctl JS ERROR check (0 errors since '{since}')")
        else:
            fails += 1
            print(f"[FAIL] journalctl JS ERROR check ({len(js_errs)} errors since '{since}'):")
            for ln in js_errs[:15]:
                print(f"  {ln}")
else:
    print("[WARN] journalctl not found on remote host; skipped JS ERROR check")

# 6. M11 LogonUI & GDM system extension checks
import hashlib, stat
user_logon_dir = home / ".local/share/aero7-glass/logon"
user_logon_files = [p for p in user_logon_dir.glob("*") if p.is_file()] if user_logon_dir.is_dir() else []
user_core = home / ".local/share/gnome-shell/extensions/aero7-glass@aero7-theme/modules/logonCore.js"
gdm_ext_dir = Path("/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme")
sys_logon_dir = Path("/usr/share/aero7-glass/logon")
sys_bg_dir = Path("/usr/share/backgrounds/aero7-glass")
gdm_dconf = Path("/etc/dconf/db/gdm.d/99-aero7-glass")
gdm_backup = Path("/usr/share/gnome-shell/gnome-shell-theme.gresource.aero7-backup")

m11_errs = []
if not user_core.is_file():
    m11_errs.append("missing user extension modules/logonCore.js")
if len(user_logon_files) < 30:
    m11_errs.append(f"user logon sprites < 30 (found {len(user_logon_files)})")

gdm_summary = "not-installed"
if gdm_ext_dir.is_dir():
    gdm_meta_p = gdm_ext_dir / "metadata.json"
    gdm_core = gdm_ext_dir / "logonCore.js"
    if not gdm_meta_p.is_file():
        m11_errs.append("missing GDM metadata.json")
    else:
        meta = json.loads(gdm_meta_p.read_text(encoding="utf-8"))
        if meta.get("session-modes") != ["gdm"]:
            m11_errs.append(f"GDM session-modes invalid: {meta.get('session-modes')}")
    if not gdm_core.is_file():
        m11_errs.append("missing GDM logonCore.js")
    elif user_core.is_file() and hashlib.sha256(gdm_core.read_bytes()).hexdigest() != hashlib.sha256(user_core.read_bytes()).hexdigest():
        m11_errs.append("GDM logonCore.js SHA-256 differs from user extension")
    sys_logon_files = [p for p in sys_logon_dir.glob("*") if p.is_file()] if sys_logon_dir.is_dir() else []
    if len(sys_logon_files) < 30:
        m11_errs.append(f"system logon sprites < 30 (found {len(sys_logon_files)})")
    else:
        unreadable = [p.name for p in sys_logon_files if not (p.stat().st_mode & stat.S_IROTH)]
        if unreadable:
            m11_errs.append(f"non-world-readable logon sprites: {unreadable[:5]}")
    if not (sys_bg_dir / "aero7-logon.png").is_file():
        m11_errs.append("missing /usr/share/backgrounds/aero7-glass/aero7-logon.png")
    brand_zh = (sys_bg_dir / "aero7-logon-brand-zh.png").is_file()
    brand_en = (sys_bg_dir / "aero7-logon-brand.png").is_file()
    if not gdm_dconf.is_file():
        m11_errs.append("missing /etc/dconf/db/gdm.d/99-aero7-glass")
    else:
        dtxt = gdm_dconf.read_text(encoding="utf-8")
        if "aero7-logon@aero7-theme" not in dtxt:
            m11_errs.append("99-aero7-glass missing aero7-logon@aero7-theme")
        if not Path("/etc/dconf/db/gdm").is_file():
            m11_errs.append("compiled /etc/dconf/db/gdm binary missing")
    if not gdm_backup.is_file():
        m11_errs.append("missing immutable gnome-shell-theme.gresource.aero7-backup")
    acct_icon = Path(f"/var/lib/AccountsService/icons/{user}").is_file()
    face_icon = (home / ".face").is_file()
    gdm_summary = f"ext=OK, sys_sprites={len(sys_logon_files)}, brand_zh={'yes' if brand_zh else 'no'}, brand_en={'yes' if brand_en else 'no'}, dconf=OK, backup=OK, acct_avatar={'yes' if acct_icon else 'no'}, dotface={'yes' if face_icon else 'no'}"

if not m11_errs:
    print(f"[PASS] M11 LogonUI & GDM (user_sprites={len(user_logon_files)}, gdm=[{gdm_summary}])")
else:
    fails += 1
    print(f"[FAIL] M11 LogonUI & GDM ({len(m11_errs)} issues): {'; '.join(m11_errs)}")

print(f"=== Verify {'PASSED' if fails == 0 else 'FAILED'} (failures={fails}) ===")
sys.exit(0 if fails == 0 else 1)
'@
        Invoke-RemotePython -Cfg $cfg -EnvPrefix "AERO7_VERIFY_CFG_B64=$verifyCfgB64" -PythonCode $verifyPy
    }

    "rollback" {
        $gdmFlag = if ($RestoreGdm) { " --restore-gdm" } else { "" }
        $probeOut = (Invoke-RemoteSsh -Cfg $cfg -RemoteCmd "if [ -f /tmp/aero7-dist/uninstall.sh ]; then echo PRESENT; else echo MISSING; fi") -join ""
        if ($probeOut.Trim() -eq "PRESENT") {
            Invoke-RemoteSsh -Cfg $cfg -RemoteCmd "bash /tmp/aero7-dist/uninstall.sh --user $u$gdmFlag"
        } else {
            $localUninstall = Join-Path $RepoRoot "src\scripts\uninstall.sh"
            if (-not (Test-Path -LiteralPath $localUninstall)) {
                throw "Local uninstall script not found: $localUninstall"
            }
            Write-Host "[remote] /tmp/aero7-dist/uninstall.sh missing; uploading LF-clean src/scripts/uninstall.sh -> /tmp/aero7-uninstall.sh"
            $tmpUninstall = Join-Path $env:TEMP ("aero7-uninstall-" + [guid]::NewGuid().ToString("N").Substring(0, 8) + ".sh")
            try {
                $rawText = [System.IO.File]::ReadAllText($localUninstall, [System.Text.Encoding]::UTF8)
                $lfText = $rawText -replace "`r`n", "`n"
                $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
                [System.IO.File]::WriteAllText($tmpUninstall, $lfText, $utf8NoBom)
                Invoke-RemoteScp -Cfg $cfg -LocalPath $tmpUninstall -RemotePath "/tmp/aero7-uninstall.sh"
                Invoke-RemoteSsh -Cfg $cfg -RemoteCmd "chmod +x /tmp/aero7-uninstall.sh && bash /tmp/aero7-uninstall.sh --user $u$gdmFlag; rc=`$?; rm -f /tmp/aero7-uninstall.sh; exit `$rc"
            } finally {
                if (Test-Path -LiteralPath $tmpUninstall) { Remove-Item -Force -LiteralPath $tmpUninstall -ErrorAction SilentlyContinue }
            }
        }
    }

    "capture" {
        [string[]]$vmList = if ($Vm -eq "both") { @("alma", "win7") } else { @($Vm) }
        $isMulti = $vmList.Count -gt 1
        foreach ($vmName in $vmList) {
            $dest = Resolve-CaptureTargetPath -BaseOut $OutPath -VmTag $vmName -SceneTag $UiScene -Multiple $isMulti
            Invoke-CaptureTarget -Cfg $cfg -VmName $vmName -OutputFile $dest | Out-Null
        }
    }

    "ui" {
        if ($UiScene -eq "none") {
            throw "Specify -UiScene (e.g. start-menu, desktop, explorer, control-panel, taskmgr, shutdown, snipping, flip3d, esc, close-apps)."
        }
        Invoke-RemoteUiScene -Cfg $cfg -Scene $UiScene -Extra $ExtraArgs -SettleMs $WaitMs
    }

    "visual-loop" {
        if (-not $SkipSync) {
            Invoke-IncrementalSync -Cfg $cfg -TargetName $Target
        }
        if ($UiScene -ne "none") {
            Invoke-RemoteUiScene -Cfg $cfg -Scene $UiScene -Extra $ExtraArgs -SettleMs $WaitMs
        }
        [string[]]$vmList = if ($AlsoCaptureWin7 -or $Vm -eq "both") { @("alma", "win7") } else { @($Vm) }
        $isMulti = $vmList.Count -gt 1
        try {
            foreach ($vmName in $vmList) {
                $dest = Resolve-CaptureTargetPath -BaseOut $OutPath -VmTag $vmName -SceneTag $UiScene -Multiple $isMulti
                Invoke-CaptureTarget -Cfg $cfg -VmName $vmName -OutputFile $dest | Out-Null
            }
        } finally {
            if ($CleanupAfter -and $UiScene -ne "none") {
                $cleanupScene = if ($UiScene -in @("start-menu", "flip3d")) { "esc" } else { "close-apps" }
                Invoke-RemoteUiScene -Cfg $cfg -Scene $cleanupScene -SettleMs 250
            }
        }
    }

    "win7-uxtheme" {
        $guestExe = Ensure-Win7OracleBinary -Cfg $cfg -ForceRebuild:$ForceRebuildOracle
        $guestJson = "C:\Windows\Temp\aero7_win7_uxtheme.json"
        $destJson = if ($OutPath) {
            if ([System.IO.Path]::IsPathRooted($OutPath)) { $OutPath } else { Join-Path $RepoRoot $OutPath }
        } else {
            Join-Path $RepoRoot "build\oracle\win7_uxtheme.json"
        }
        Invoke-Win7OracleCommand -Cfg $cfg -GuestExe $guestExe -OracleArgs @("uxtheme", $guestJson)
        Copy-FromWin7Guest -Cfg $cfg -GuestPath $guestJson -HostPath $destJson
        Write-Host "[Win7-Oracle] UxTheme + SPI + DWM spec saved -> $destJson"
    }

    "win7-inspect" {
        $guestExe = Ensure-Win7OracleBinary -Cfg $cfg -ForceRebuild:$ForceRebuildOracle
        $guestJson = "C:\Windows\Temp\aero7_win7_inspect.json"
        $destJson = if ($OutPath) {
            if ([System.IO.Path]::IsPathRooted($OutPath)) { $OutPath } else { Join-Path $RepoRoot $OutPath }
        } else {
            Join-Path $RepoRoot "build\oracle\win7_inspect.json"
        }
        Invoke-Win7OracleCommand -Cfg $cfg -GuestExe $guestExe -OracleArgs @("inspect", $guestJson)
        Copy-FromWin7Guest -Cfg $cfg -GuestPath $guestJson -HostPath $destJson
        Write-Host "[Win7-Oracle] Geometry snapshot saved -> $destJson"
    }

    "win7-scene" {
        $guestExe = Ensure-Win7OracleBinary -Cfg $cfg -ForceRebuild:$ForceRebuildOracle
        $tag = [guid]::NewGuid().ToString("N").Substring(0, 8)
        $guestDir = "C:\Windows\Temp\aero7_scene_$tag"
        $guestTar = "$guestDir.tar"
        $destDir = if ($OutPath) {
            if ([System.IO.Path]::IsPathRooted($OutPath)) { $OutPath } else { Join-Path $RepoRoot $OutPath }
        } else {
            Join-Path $RepoRoot "build\oracle\win7_scene_$Win7Scene"
        }
        $oArgs = @("scene", $Win7Scene, $guestDir)
        if ($ExtraArgs) { $oArgs += ($ExtraArgs -split '\s+') }
        $localTar = Join-Path $env:TEMP "aero7_win7_scene_$tag.tar"
        try {
            Invoke-Win7OracleCommand -Cfg $cfg -GuestExe $guestExe -OracleArgs $oArgs
            Copy-FromWin7Guest -Cfg $cfg -GuestPath $guestTar -HostPath $localTar
            Expand-TarArchive -TarPath $localTar -DestDir $destDir
            Write-Host "[Win7-Oracle] Scene '$Win7Scene' unpacked -> $destDir"
        } finally {
            if (Test-Path -LiteralPath $localTar) { Remove-Item -Force -LiteralPath $localTar -ErrorAction SilentlyContinue }
            if ($CleanupAfter) {
                $cleanCmd = if ($Win7Scene -in @("start-menu", "win-p", "flip3d")) { "esc" } else { "close-apps" }
                try { Invoke-Win7OracleCommand -Cfg $cfg -GuestExe $guestExe -OracleArgs @("scene", $cleanCmd, "C:\Windows\Temp\aero7_clean_$tag") } catch {}
            }
        }
    }

    "win7-motion" {
        $guestExe = Ensure-Win7OracleBinary -Cfg $cfg -ForceRebuild:$ForceRebuildOracle
        $roiParts = $Roi.Split(",") | ForEach-Object { [int]$_.Trim() }
        if ($roiParts.Count -ne 4) { throw "Invalid -Roi '$Roi' (expected 'x,y,w,h')" }
        $tag = [guid]::NewGuid().ToString("N").Substring(0, 8)
        $guestDir = "C:\Windows\Temp\aero7_motion_$tag"
        $guestTar = "$guestDir.tar"
        $destDir = if ($OutPath) {
            if ([System.IO.Path]::IsPathRooted($OutPath)) { $OutPath } else { Join-Path $RepoRoot $OutPath }
        } else {
            Join-Path $RepoRoot "build\oracle\win7_motion_$Win7Scene"
        }
        $oArgs = @(
            "motion", $Win7Scene, $guestDir,
            "$($roiParts[0])", "$($roiParts[1])", "$($roiParts[2])", "$($roiParts[3])",
            "$DurationMs", "$TriggerDelayMs"
        )
        if ($ExtraArgs) { $oArgs += ($ExtraArgs -split '\s+') }
        $localTar = Join-Path $env:TEMP "aero7_win7_motion_$tag.tar"
        try {
            Invoke-Win7OracleCommand -Cfg $cfg -GuestExe $guestExe -OracleArgs $oArgs
            Copy-FromWin7Guest -Cfg $cfg -GuestPath $guestTar -HostPath $localTar
            Expand-TarArchive -TarPath $localTar -DestDir $destDir
            $visualDiff = Join-Path $PSScriptRoot "visual_diff.py"
            $manPath = Join-Path $destDir "motion_manifest.json"
            if ((Test-Path -LiteralPath $visualDiff) -and (Test-Path -LiteralPath $manPath)) {
                & python $visualDiff filmstrip --manifest $manPath --out $destDir
            }
            Write-Host "[Win7-Oracle] Motion '$Win7Scene' unpacked & analyzed -> $destDir"
        } finally {
            if (Test-Path -LiteralPath $localTar) { Remove-Item -Force -LiteralPath $localTar -ErrorAction SilentlyContinue }
            if ($CleanupAfter) {
                $cleanCmd = if ($Win7Scene -in @("start-menu", "win-p", "flip3d")) { "esc" } else { "close-apps" }
                try { Invoke-Win7OracleCommand -Cfg $cfg -GuestExe $guestExe -OracleArgs @("scene", $cleanCmd, "C:\Windows\Temp\aero7_clean_$tag") } catch {}
            }
        }
    }

    "win7-calibrate" {
        $guestExe = Ensure-Win7OracleBinary -Cfg $cfg -ForceRebuild:$ForceRebuildOracle
        $tag = [guid]::NewGuid().ToString("N").Substring(0, 8)
        $guestDir = "C:\Windows\Temp\aero7_calib_$tag"
        $guestTar = "$guestDir.tar"
        $destDir = if ($OutPath) {
            if ([System.IO.Path]::IsPathRooted($OutPath)) { $OutPath } else { Join-Path $RepoRoot $OutPath }
        } else {
            Join-Path $RepoRoot "build\oracle\win7_calibrate"
        }
        $localTar = Join-Path $env:TEMP "aero7_win7_calib_$tag.tar"
        try {
            Invoke-Win7OracleCommand -Cfg $cfg -GuestExe $guestExe -OracleArgs @("calibrate", $guestDir)
            Copy-FromWin7Guest -Cfg $cfg -GuestPath $guestTar -HostPath $localTar
            Expand-TarArchive -TarPath $localTar -DestDir $destDir
            $visualDiff = Join-Path $PSScriptRoot "visual_diff.py"
            $metaPath = Join-Path $destDir "win7_glass_calib_meta.json"
            $optOut = Join-Path $destDir "win7_optics_report.json"
            if ((Test-Path -LiteralPath $visualDiff) -and (Test-Path -LiteralPath $metaPath)) {
                & python $visualDiff optics --meta $metaPath --out $optOut
            }
            Write-Host "[Win7-Oracle] DWM glass optical calibration complete -> $destDir"
        } finally {
            if (Test-Path -LiteralPath $localTar) { Remove-Item -Force -LiteralPath $localTar -ErrorAction SilentlyContinue }
        }
    }

    "optical-audit" {
        $auditDir = if ($OutPath) {
            if ([System.IO.Path]::IsPathRooted($OutPath)) { $OutPath } else { Join-Path $RepoRoot $OutPath }
        } else {
            Join-Path $RepoRoot "build\captures\audit_5scenes"
        }
        $verifier = Join-Path $PSScriptRoot "verify_5scenes_optical.py"
        if (-not (Test-Path -LiteralPath $verifier)) {
            throw "Missing 5-scene optical guardrail script: $verifier"
        }
        $pick = {
            param([string[]]$names)
            foreach ($n in $names) {
                $p = Join-Path $auditDir $n
                if (Test-Path -LiteralPath $p) { return $p }
            }
            return $null
        }
        $pDesk = & $pick @("b2_01_desktop.png", "alma_01_desktop.png", "desktop.png")
        $pStart = & $pick @("b2_02_startmenu.png", "alma_02_startmenu.png", "startmenu.png")
        $pWin = & $pick @("b2_03_both_windows.png", "b2_03_explorer_cp.png", "alma_03_explorer_cp.png", "windows.png")
        $pLock = & $pick @("b2_04_lockscreen.png", "alma_04_lockscreen.png", "lockscreen.png")
        $pGdm = & $pick @("b2_05_gdm.png", "alma_05_gdm.png", "gdm.png")
        if (-not ($pDesk -and $pStart -and $pWin -and $pLock -and $pGdm)) {
            throw "Missing one or more 5-scene PNGs in '$auditDir' (expected desktop/startmenu/windows/lockscreen/gdm)."
        }
        $pyArgs = @(
            $verifier,
            "--desktop", $pDesk,
            "--startmenu", $pStart,
            "--windows", $pWin,
            "--lockscreen", $pLock,
            "--gdm", $pGdm,
            "--scorecard",
            "--session", "gnome49",
            "--json-out", (Join-Path $auditDir "optical_audit_report.json")
        )
        $w7Desk = & $pick @("win7_01_desktop.png")
        $w7Start = & $pick @("win7_02_startmenu.png")
        if ($w7Desk) { $pyArgs += @("--win7-desktop", $w7Desk) }
        if ($w7Start) { $pyArgs += @("--win7-startmenu", $w7Start) }
        & python @pyArgs
        if ($LASTEXITCODE -ne 0) {
            throw "5-scene optical audit FAILED (exit=$LASTEXITCODE). Inspect '$auditDir\optical_audit_report.json'."
        }
    }

    "alma-motion" {
        $destDir = if ($OutPath) {
            if ([System.IO.Path]::IsPathRooted($OutPath)) { $OutPath } else { Join-Path $RepoRoot $OutPath }
        } else {
            Join-Path $RepoRoot "build\oracle\alma_motion_$UiScene"
        }
        try {
            $manPath = Invoke-AlmaMotionCapture -Cfg $cfg -Scene $UiScene -Extra $ExtraArgs -RoiSpec $Roi -DurationMs $DurationMs -TriggerDelayMs $TriggerDelayMs -DestDir $destDir
            $visualDiff = Join-Path $PSScriptRoot "visual_diff.py"
            if ((Test-Path -LiteralPath $visualDiff) -and (Test-Path -LiteralPath $manPath)) {
                & python $visualDiff filmstrip --manifest $manPath --out $destDir
            }
            Write-Host "[Aero7-Motion] AlmaLinux motion '$UiScene' analyzed -> $destDir"
        } finally {
            if ($CleanupAfter -and $UiScene -ne "none") {
                $cleanupScene = if ($UiScene -in @("start-menu", "flip3d", "win-p", "alt-tab")) { "esc" } else { "close-apps" }
                Invoke-RemoteUiScene -Cfg $cfg -Scene $cleanupScene -SettleMs 250
            }
        }
    }
}
