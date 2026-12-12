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
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("status", "deploy", "sync", "logs", "gsettings", "smoke", "verify", "rollback")]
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
    param(
        [hashtable]$Cfg,
        [string]$RemoteCmd,
        [string]$StdinText = $null
    )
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
    $dest = "$($Cfg.ssh_user)@$($Cfg.host):$RemotePath"
    $scpOpts = @("-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10")
    Invoke-WithAskPass -Cfg $Cfg -Body {
        & $Cfg.scp_exe @scpOpts $LocalPath $dest
        if ($LASTEXITCODE -ne 0) { throw "SCP failed with exit code $LASTEXITCODE" }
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
        # Force [string[]] so PowerShell 5.1 never unrolls a single-element @($Target) into a bare System.String
        [string[]]$targets = if ($Target -eq "all") {
            @("extension", "themes", "explorer", "taskmgr", "apps")
        } else {
            @($Target)
        }
        $distDir = Join-Path $RepoRoot "dist"
        foreach ($t in $targets) {
            $tPath = Join-Path $distDir $t
            if (-not (Test-Path -LiteralPath $tPath)) {
                throw "Sync target directory not found in dist/: $tPath (re-run without -SkipBuild)"
            }
        }
        $tarPath = Join-Path $env:TEMP ("aero7-sync-" + [guid]::NewGuid().ToString("N").Substring(0, 8) + ".tar.gz")
        if (Test-Path $tarPath) { Remove-Item -Force $tarPath }
        Write-Host "[local] Packing incremental targets: $($targets -join ', ')"
        [string[]]$tarArgs = @("-czf", $tarPath, "-C", $distDir) + $targets
        & tar @tarArgs
        if ($LASTEXITCODE -ne 0) { throw "tar failed ($LASTEXITCODE)" }
        try {
            Invoke-RemoteScp -Cfg $cfg -LocalPath $tarPath -RemotePath "/tmp/aero7-sync.tar.gz"
            $homeDir = "/home/$u"
            $steps = @(
                "rm -rf /tmp/aero7-sync && mkdir -p /tmp/aero7-sync && tar -xzf /tmp/aero7-sync.tar.gz -C /tmp/aero7-sync"
            )
            if ($targets -contains "extension") {
                $extDst = "$homeDir/.local/share/gnome-shell/extensions/aero7-glass@aero7-theme"
                $steps += "mkdir -p '$homeDir/.local/share/gnome-shell/extensions' && rm -rf '$extDst' && cp -r /tmp/aero7-sync/extension/aero7-glass@aero7-theme '$extDst' && glib-compile-schemas '$extDst/schemas' && chown -R ${u}:${u} '$extDst'"
            }
            if ($targets -contains "themes") {
                $steps += "mkdir -p '$homeDir/.themes' '$homeDir/.config/gtk-4.0' && rm -rf '$homeDir/.themes/Aero7-Glass' && cp -r /tmp/aero7-sync/themes/Aero7-Glass '$homeDir/.themes/Aero7-Glass' && cp /tmp/aero7-sync/themes/Aero7-Glass/gtk-4.0/gtk.css '$homeDir/.config/gtk-4.0/gtk.css' && chown -R ${u}:${u} '$homeDir/.themes/Aero7-Glass' '$homeDir/.config/gtk-4.0/gtk.css'"
            }
            if ($targets -contains "explorer") {
                $steps += "mkdir -p '$homeDir/.local/share' && rm -rf '$homeDir/.local/share/aero7-explorer' && cp -r /tmp/aero7-sync/explorer '$homeDir/.local/share/aero7-explorer' && chmod +x '$homeDir/.local/share/aero7-explorer/aero7_explorer.py' && chown -R ${u}:${u} '$homeDir/.local/share/aero7-explorer'"
            }
            if ($targets -contains "taskmgr") {
                $steps += "mkdir -p '$homeDir/.local/share' && rm -rf '$homeDir/.local/share/aero7-taskmgr' && cp -r /tmp/aero7-sync/taskmgr '$homeDir/.local/share/aero7-taskmgr' && chmod +x '$homeDir/.local/share/aero7-taskmgr/aero7_taskmgr.py' && chown -R ${u}:${u} '$homeDir/.local/share/aero7-taskmgr'"
            }
            if ($targets -contains "apps") {
                $steps += "mkdir -p '$homeDir/.local/share' && rm -rf '$homeDir/.local/share/aero7-apps' && cp -r /tmp/aero7-sync/apps '$homeDir/.local/share/aero7-apps' && chmod +x '$homeDir/.local/share/aero7-apps'/*/*.py && chown -R ${u}:${u} '$homeDir/.local/share/aero7-apps'"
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
    ("explorer", home / ".local/share/aero7-explorer", "aero7_explorer"),
    ("taskmgr", home / ".local/share/aero7-taskmgr", "aero7_taskmgr"),
    ("controlpanel", home / ".local/share/aero7-apps/controlpanel", "aero7_control_panel"),
    ("controlpanel/pages_hardware", home / ".local/share/aero7-apps/controlpanel", "pages_hardware"),
    ("photoviewer", home / ".local/share/aero7-apps/photoviewer", "aero7_photoviewer"),
    ("calc", home / ".local/share/aero7-apps/calc", "aero7_calc"),
    ("notepad", home / ".local/share/aero7-apps/notepad", "aero7_notepad"),
    ("run", home / ".local/share/aero7-apps/run", "aero7_run"),
    ("snipping", home / ".local/share/aero7-apps/snipping", "aero7_snipping"),
    ("gadgets", home / ".local/share/aero7-apps/gadgets", "aero7_gadgets"),
]
apps_root = str(home / ".local/share/aero7-apps")
import_failures = []
for label, mod_dir, mod_name in app_modules:
    imp_code = (
        "import importlib, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "importlib.import_module(sys.argv[3])\n"
    )
    res = run_as_user(["python3", "-c", imp_code, apps_root, str(mod_dir), mod_name])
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

print(f"=== Verify {'PASSED' if fails == 0 else 'FAILED'} (failures={fails}) ===")
sys.exit(0 if fails == 0 else 1)
'@
        Invoke-RemotePython -Cfg $cfg -EnvPrefix "AERO7_VERIFY_CFG_B64=$verifyCfgB64" -PythonCode $verifyPy
    }

    "rollback" {
        $gdmFlag = if ($RestoreGdm) { " --restore-gdm" } else { "" }
        $cmd = "if [ -f /tmp/aero7-dist/uninstall.sh ]; then bash /tmp/aero7-dist/uninstall.sh --user $u$gdmFlag; else echo 'ERROR: /tmp/aero7-dist/uninstall.sh not found'; exit 1; fi"
        Invoke-RemoteSsh -Cfg $cfg -RemoteCmd $cmd
    }
}
