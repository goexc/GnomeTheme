<#
.SYNOPSIS
    Aero7 Glass Suite - Windows 7 Ultimate System Icons & Assets Collector
    Compatible with stock Windows 7 RTM/SP1 (PowerShell 2.0+, .NET 2.0/3.5+, zero extra software).

.DESCRIPTION
    Collects authentic Windows 7 system icon libraries (.dll / .exe / .cpl), Aero visual style
    (aero.msstyles & shellstyle.dll), Explorer navigation & Start Orb bitmaps, system tray icon
    libraries, Windows Aero cursors (.cur / .ani + registry schemes), Desktop Gadgets assets,
    User Account Pictures, wallpapers, and optional sounds/fonts, then packages them into a
    single ZIP archive structured directly for GnomeTheme (`win_asset_converter.py` & `import_win7_pack.py`).

.PARAMETER Mode
    Collection scope: Minimal, Standard (default), or Full (+ all wallpapers & system sounds).

.PARAMETER OutDir
    Directory where the output ZIP archive will be written (defaults to script directory, or Desktop if read-only).

.PARAMETER IncludeFonts
    Also collect Windows 7 Segoe UI typography reference fonts (segoeui*.ttf / seguisym.ttf).

.PARAMETER KeepStaging
    Keep the temporary uncompressed staging folder alongside the ZIP archive.

.PARAMETER ForcePureZip
    Force using the built-in .NET 2.0/3.5 DeflateStream ZIP writer instead of .NET 4.5+ ZipFile.
#>

param(
    [string]$Mode = "Standard",
    [string]$OutDir = "",
    [switch]$IncludeFonts,
    [switch]$KeepStaging,
    [switch]$ForcePureZip
)

$ErrorActionPreference = "Continue"

# ---------------------------------------------------------------------------
# 0. PowerShell 2.0 Compatible Helpers
# ---------------------------------------------------------------------------

$ScriptPath = $MyInvocation.MyCommand.Definition
$ScriptDir = Split-Path -Parent $ScriptPath

function Normalize-Mode {
    param([string]$RawMode)
    if ($null -eq $RawMode -or $RawMode.Trim() -eq "") { return "Standard" }
    switch ($RawMode.Trim().ToLower()) {
        "minimal"  { return "Minimal" }
        "min"      { return "Minimal" }
        "1"        { return "Standard" }
        "standard" { return "Standard" }
        "std"      { return "Standard" }
        "2"        { return "Full" }
        "full"     { return "Full" }
        "all"      { return "Full" }
        "3"        { return "Minimal" }
        default    { return "Standard" }
    }
}

$Mode = Normalize-Mode $Mode

function Escape-JsonString {
    param([string]$Text)
    if ($null -eq $Text) { return "" }
    $sb = New-Object System.Text.StringBuilder
    for ($i = 0; $i -lt $Text.Length; $i++) {
        $ch = $Text[$i]
        $code = [int][char]$ch
        switch ($ch) {
            '"'  { [void]$sb.Append('\"') }
            '\'  { [void]$sb.Append('\\') }
            "`b" { [void]$sb.Append('\b') }
            "`f" { [void]$sb.Append('\f') }
            "`n" { [void]$sb.Append('\n') }
            "`r" { [void]$sb.Append('\r') }
            "`t" { [void]$sb.Append('\t') }
            default {
                if ($code -lt 32) {
                    [void]$sb.Append(('\u{0:x4}' -f $code))
                } else {
                    [void]$sb.Append($ch)
                }
            }
        }
    }
    return $sb.ToString()
}

function Write-Utf8NoBom {
    param([string]$Path, [string]$Content)
    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        [void](New-Item -ItemType Directory -Path $parent -Force)
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $utf8NoBom)
}

function Format-Bytes {
    param([long]$Bytes)
    if ($Bytes -ge 1073741824) { return ("{0:N2} GB" -f ($Bytes / 1073741824.0)) }
    if ($Bytes -ge 1048576)    { return ("{0:N2} MB" -f ($Bytes / 1048576.0)) }
    if ($Bytes -ge 1024)       { return ("{0:N1} KB" -f ($Bytes / 1024.0)) }
    return ("{0} B" -f $Bytes)
}

function Test-DirWritable {
    param([string]$DirPath)
    if (-not $DirPath) { return $false }
    try {
        if (-not (Test-Path -LiteralPath $DirPath)) {
            [void](New-Item -ItemType Directory -Path $DirPath -Force)
        }
        $probe = [System.IO.Path]::Combine($DirPath, (".aero7_write_test_" + [System.Guid]::NewGuid().ToString("N") + ".tmp"))
        [System.IO.File]::WriteAllText($probe, "ok")
        [System.IO.File]::Delete($probe)
        return $true
    } catch {
        return $false
    }
}

# ---------------------------------------------------------------------------
# 1. Detect System Paths (WOW64-safe on 64-bit Windows 7)
# ---------------------------------------------------------------------------

$WindowsDir = $env:SystemRoot
if (-not $WindowsDir) { $WindowsDir = "C:\Windows" }

$IsWow64 = ([IntPtr]::Size -eq 4) -and ($null -ne $env:PROCESSOR_ARCHITEW6432) -and ($env:PROCESSOR_ARCHITEW6432 -ne "")
$SysNativePath = [System.IO.Path]::Combine($WindowsDir, "Sysnative")
if ($IsWow64 -and (Test-Path -LiteralPath $SysNativePath)) {
    $System32Dir = $SysNativePath
} else {
    $System32Dir = [System.IO.Path]::Combine($WindowsDir, "System32")
}

$SystemResourcesDir = [System.IO.Path]::Combine($WindowsDir, "SystemResources")

$ProgramFilesDir = $env:ProgramW6432
if (-not $ProgramFilesDir) { $ProgramFilesDir = $env:ProgramFiles }
if (-not $ProgramFilesDir) { $ProgramFilesDir = "C:\Program Files" }

$ProgramFilesX86Dir = [System.Environment]::GetEnvironmentVariable("ProgramFiles(x86)")

$ProgramDataDir = $env:ProgramData
if (-not $ProgramDataDir) { $ProgramDataDir = "C:\ProgramData" }

# Gather OS info safely via WMI (PS 2.0 built-in)
$OsCaption = "Windows"
$OsVersion = [System.Environment]::OSVersion.Version.ToString()
$OsArch = if ($IsWow64 -or [IntPtr]::Size -eq 8) { "64-bit" } else { "32-bit" }
$OsBuild = [string][System.Environment]::OSVersion.Version.Build
$OsSP = ""
try {
    $wmiOs = Get-WmiObject -Class Win32_OperatingSystem -ErrorAction Stop
    if ($wmiOs) {
        if ($wmiOs.Caption) { $OsCaption = $wmiOs.Caption.Trim() }
        if ($wmiOs.Version) { $OsVersion = $wmiOs.Version.Trim() }
        if ($wmiOs.BuildNumber) { $OsBuild = [string]$wmiOs.BuildNumber }
        if ($wmiOs.OSArchitecture) { $OsArch = $wmiOs.OSArchitecture.Trim() }
        if ($wmiOs.CSDVersion) { $OsSP = $wmiOs.CSDVersion.Trim() }
    }
} catch {
    # Fallback to .NET OSVersion info above
}

$ComputerName = $env:COMPUTERNAME
if (-not $ComputerName) { $ComputerName = "WIN7" }
$SafeHost = [System.Text.RegularExpressions.Regex]::Replace($ComputerName, '[^A-Za-z0-9_-]', '_')
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$PackBaseName = "win7-assets-$SafeHost-$Timestamp"

# Resolve writable output directory
if (-not $OutDir -or $OutDir.Trim() -eq "") {
    if (Test-DirWritable $ScriptDir) {
        $OutDir = $ScriptDir
    } else {
        $DesktopDir = [System.Environment]::GetFolderPath("Desktop")
        if (Test-DirWritable $DesktopDir) {
            $OutDir = $DesktopDir
        } else {
            $OutDir = $env:TEMP
        }
    }
} else {
    if (-not (Test-Path -LiteralPath $OutDir)) {
        [void](New-Item -ItemType Directory -Path $OutDir -Force)
    }
}

$StagingDir = [System.IO.Path]::Combine($OutDir, ($PackBaseName + "_staging"))
$ZipPath = [System.IO.Path]::Combine($OutDir, ($PackBaseName + ".zip"))

Write-Host ""
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  Aero7 Glass Suite - Windows 7 系统图标与参考资源打包工具" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host ("  操作系统  : {0} {1} ({2}, Build {3})" -f $OsCaption, $OsSP, $OsArch, $OsBuild)
Write-Host ("  采集模式  : {0}{1}" -f $Mode, $(if ($IncludeFonts) { " + Segoe UI Fonts" } else { "" }))
Write-Host ("  System32  : {0}" -f $System32Dir)
Write-Host ("  输出目录  : {0}" -f $OutDir)
Write-Host ("  目标压缩包: {0}" -f $ZipPath)
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host ""

if (-not ($OsVersion -like "6.1*")) {
    Write-Host "[提示] 当前检测到的系统版本为 $OsVersion（非 Windows 7 / 6.1），脚本仍会尽力采集兼容资源。" -ForegroundColor Yellow
}

# Create fresh staging directory
if (Test-Path -LiteralPath $StagingDir) {
    Remove-Item -LiteralPath $StagingDir -Recurse -Force -ErrorAction SilentlyContinue
}
[void](New-Item -ItemType Directory -Path $StagingDir -Force)

# ---------------------------------------------------------------------------
# 2. Robust File & Directory Copy Engine (Handles In-Use System Binaries)
# ---------------------------------------------------------------------------

$Collected = New-Object System.Collections.ArrayList
$Missing = New-Object System.Collections.ArrayList
$Errors = New-Object System.Collections.ArrayList
$SeenRel = New-Object System.Collections.Hashtable
$script:TotalBytes = [long]0

function Copy-FileStreamSafe {
    param([string]$SourcePath, [string]$DestPath)
    $parent = Split-Path -Parent $DestPath
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        [void](New-Item -ItemType Directory -Path $parent -Force)
    }
    try {
        [System.IO.File]::Copy($SourcePath, $DestPath, $true)
        try { [System.IO.File]::SetAttributes($DestPath, [System.IO.FileAttributes]::Normal) } catch {}
        return $true
    } catch {
        # Fallback: open with FileShare.ReadWrite | FileShare.Delete for locked executables/DLLs
        $inStream = $null
        $outStream = $null
        try {
            $share = [System.IO.FileShare]::ReadWrite -bor [System.IO.FileShare]::Delete
            $inStream = New-Object System.IO.FileStream($SourcePath, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, $share)
            $outStream = New-Object System.IO.FileStream($DestPath, [System.IO.FileMode]::Create, [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
            $buf = New-Object byte[] 65536
            while (($read = $inStream.Read($buf, 0, $buf.Length)) -gt 0) {
                $outStream.Write($buf, 0, $read)
            }
            $outStream.Flush()
            return $true
        } catch {
            return $false
        } finally {
            if ($null -ne $inStream)  { $inStream.Close() }
            if ($null -ne $outStream) { $outStream.Close() }
        }
    }
}

function Collect-SingleFile {
    param(
        [string]$SourcePath,
        [string]$RelDest,
        [string]$Category,
        [bool]$Optional = $false
    )
    $relNorm = $RelDest.Replace("/", "\").TrimStart("\")
    $relKey = $relNorm.ToLower()
    if ($SeenRel.ContainsKey($relKey)) { return $true }

    if (-not (Test-Path -LiteralPath $SourcePath -PathType Leaf)) {
        if (-not $Optional) {
            [void]$Missing.Add(@{
                category = $Category
                source   = $SourcePath
                relative = $relNorm.Replace("\", "/")
            })
        }
        return $false
    }

    $destFull = [System.IO.Path]::Combine($StagingDir, $relNorm)
    $ok = Copy-FileStreamSafe -SourcePath $SourcePath -DestPath $destFull
    if (-not $ok) {
        [void]$Errors.Add(@{
            category = $Category
            source   = $SourcePath
            relative = $relNorm.Replace("\", "/")
            reason   = "Copy failed (access denied or locked)"
        })
        return $false
    }

    $fi = New-Object System.IO.FileInfo($destFull)
    $fileVer = ""
    try {
        $extLow = $fi.Extension.ToLower()
        if ($extLow -eq ".dll" -or $extLow -eq ".exe" -or $extLow -eq ".cpl" -or $extLow -eq ".msstyles") {
            $fvi = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($SourcePath)
            if ($fvi -and $fvi.FileVersion) {
                $fileVer = $fvi.FileVersion.Trim()
            }
        }
    } catch {}

    $SeenRel[$relKey] = $true
    $script:TotalBytes += $fi.Length
    [void]$Collected.Add(@{
        category = $Category
        relative = $relNorm.Replace("\", "/")
        size     = $fi.Length
        version  = $fileVer
    })
    return $true
}

function Collect-SystemBinary {
    param(
        [string]$FileName,
        [string]$Category,
        [bool]$Optional = $false
    )
    $srcPath = [System.IO.Path]::Combine($System32Dir, $FileName)
    $relPath = [System.IO.Path]::Combine("Windows\System32", $FileName)
    $ok = Collect-SingleFile -SourcePath $srcPath -RelDest $relPath -Category $Category -Optional $Optional

    # Bonus for Windows 10/11 testing: if SystemResources\<file>.mun exists, collect it too
    $munPath = [System.IO.Path]::Combine($SystemResourcesDir, ($FileName + ".mun"))
    if (Test-Path -LiteralPath $munPath -PathType Leaf) {
        [void](Collect-SingleFile -SourcePath $munPath -RelDest ([System.IO.Path]::Combine("Windows\SystemResources", ($FileName + ".mun"))) -Category $Category -Optional $true)
    }
    return $ok
}

function Collect-ProgramFile {
    param(
        [string]$SubPath,
        [string]$Category,
        [bool]$Optional = $false
    )
    $src64 = [System.IO.Path]::Combine($ProgramFilesDir, $SubPath)
    $relPath = [System.IO.Path]::Combine("Program Files", $SubPath)
    if (Test-Path -LiteralPath $src64 -PathType Leaf) {
        return Collect-SingleFile -SourcePath $src64 -RelDest $relPath -Category $Category -Optional $Optional
    }
    if ($ProgramFilesX86Dir) {
        $src32 = [System.IO.Path]::Combine($ProgramFilesX86Dir, $SubPath)
        if (Test-Path -LiteralPath $src32 -PathType Leaf) {
            return Collect-SingleFile -SourcePath $src32 -RelDest $relPath -Category $Category -Optional $Optional
        }
    }
    return Collect-SingleFile -SourcePath $src64 -RelDest $relPath -Category $Category -Optional $Optional
}

function Collect-DirectoryTree {
    param(
        [string]$SourceRoot,
        [string]$RelRoot,
        [string]$Category,
        [string[]]$Extensions = @(),
        [bool]$Recurse = $true,
        [long]$MaxFileSizeBytes = 0
    )
    if (-not (Test-Path -LiteralPath $SourceRoot -PathType Container)) { return 0 }
    $count = 0
    try {
        $srcClean = (Get-Item -LiteralPath $SourceRoot -ErrorAction Stop).FullName.TrimEnd("\")
    } catch {
        $srcClean = $SourceRoot.TrimEnd("\")
    }
    try {
        if ($Recurse) {
            $items = @(Get-ChildItem -LiteralPath $SourceRoot -Recurse -ErrorAction SilentlyContinue | Where-Object { -not $_.PSIsContainer })
        } else {
            $items = @(Get-ChildItem -LiteralPath $SourceRoot -ErrorAction SilentlyContinue | Where-Object { -not $_.PSIsContainer })
        }
    } catch {
        $items = @()
    }

    foreach ($item in $items) {
        if ($Extensions.Length -gt 0) {
            $ext = $item.Extension.ToLower()
            $matched = $false
            foreach ($allow in $Extensions) {
                if ($ext -eq $allow.ToLower()) { $matched = $true; break }
            }
            if (-not $matched) { continue }
        }
        if ($MaxFileSizeBytes -gt 0 -and $item.Length -gt $MaxFileSizeBytes) {
            continue
        }
        $sub = $item.FullName.Substring($srcClean.Length).TrimStart("\")
        $rel = [System.IO.Path]::Combine($RelRoot, $sub)
        if (Collect-SingleFile -SourcePath $item.FullName -RelDest $rel -Category $Category -Optional $true) {
            $count++
        }
    }
    return $count
}

# ---------------------------------------------------------------------------
# 3. Step-by-Step Asset Collection
# ---------------------------------------------------------------------------

# === [1/8] Core Windows 7 Icon & Shell Resource Libraries ===
Write-Host "[1/8] 正在采集核心系统图标库与任务栏/资源管理器资源..." -ForegroundColor Green

[void](Collect-SingleFile -SourcePath ([System.IO.Path]::Combine($WindowsDir, "explorer.exe")) -RelDest "Windows\explorer.exe" -Category "core-shell")

$CoreDlls = @(
    "imageres.dll",
    "shell32.dll",
    "ExplorerFrame.dll",
    "ddores.dll",
    "ActionCenter.dll",
    "pnidui.dll",
    "SndVolSSO.dll",
    "batmeter.dll",
    "stobject.dll",
    "authui.dll"
)
foreach ($f in $CoreDlls) {
    [void](Collect-SystemBinary -FileName $f -Category "core-icons")
}

$CoreApps = @(
    "notepad.exe",
    "calc.exe",
    "cmd.exe",
    "taskmgr.exe",
    "SnippingTool.exe",
    "control.exe"
)
foreach ($f in $CoreApps) {
    [void](Collect-SystemBinary -FileName $f -Category "core-apps")
}

[void](Collect-ProgramFile -SubPath "Internet Explorer\iexplore.exe" -Category "core-apps")
[void](Collect-ProgramFile -SubPath "Windows Photo Viewer\PhotoViewer.dll" -Category "core-ui")

if ($Mode -ne "Minimal") {
    Write-Host "[2/8] 正在采集扩展系统图标库、控制面板项 (*.cpl) 与内置工具..." -ForegroundColor Green

    $ExtendedDlls = @(
        "wmploc.dll",
        "ieframe.dll",
        "moricons.dll",
        "pifmgr.dll",
        "netshell.dll",
        "networkexplorer.dll",
        "netcenter.dll",
        "van.dll",
        "wlanpref.dll",
        "themecpl.dll",
        "themeui.dll",
        "mmres.dll",
        "display.dll",
        "usercpl.dll",
        "powercpl.dll",
        "accessibilitycpl.dll",
        "ActionCenterCPL.dll",
        "FirewallControlPanel.dll",
        "wucltux.dll",
        "prnfldr.dll",
        "DeviceCenter.dll",
        "compstui.dll",
        "fontext.dll",
        "zipfldr.dll",
        "wpdshext.dll",
        "setupapi.dll",
        "devmgr.dll",
        "mmcndmgr.dll",
        "dmdskres.dll",
        "SearchFolder.dll",
        "SyncCenter.dll",
        "syncui.dll",
        "credui.dll",
        "Vault.dll",
        "gameux.dll",
        "fvecpl.dll",
        "sdcpl.dll",
        "cscui.dll",
        "mycomput.dll",
        "sud.dll",
        "OobeFldr.dll",
        "url.dll",
        "shdocvw.dll",
        "shwebsvc.dll",
        "comctl32.dll",
        "user32.dll",
        "winbrand.dll",
        "wdc.dll"
    )
    foreach ($f in $ExtendedDlls) {
        [void](Collect-SystemBinary -FileName $f -Category "extended-icons" -Optional $true)
    }

    # Collect all Control Panel applets (*.cpl)
    $cplFiles = @(Get-ChildItem -LiteralPath $System32Dir -Filter "*.cpl" -ErrorAction SilentlyContinue | Where-Object { -not $_.PSIsContainer })
    foreach ($cpl in $cplFiles) {
        [void](Collect-SystemBinary -FileName $cpl.Name -Category "control-panel" -Optional $true)
    }

    # Built-in Windows 7 apps
    [void](Collect-SingleFile -SourcePath ([System.IO.Path]::Combine($WindowsDir, "regedit.exe")) -RelDest "Windows\regedit.exe" -Category "builtin-apps" -Optional $true)

    $ExtendedApps = @(
        "mspaint.exe",
        "perfmon.exe",
        "write.exe",
        "StikyNot.exe",
        "Magnify.exe",
        "osk.exe",
        "SoundRecorder.exe",
        "sndvol.exe",
        "mstsc.exe",
        "cleanmgr.exe",
        "rstrui.exe",
        "dfrgui.exe",
        "msinfo32.exe",
        "colorcpl.exe",
        "isoburn.exe",
        "sdclt.exe",
        "mblctr.exe",
        "wfs.exe",
        "xpsrchvw.exe",
        "narrator.exe",
        "DisplaySwitch.exe",
        "UserAccountControlSettings.exe",
        "slui.exe"
    )
    foreach ($f in $ExtendedApps) {
        [void](Collect-SystemBinary -FileName $f -Category "builtin-apps" -Optional $true)
    }

    [void](Collect-ProgramFile -SubPath "Windows NT\Accessories\wordpad.exe" -Category "builtin-apps" -Optional $true)
    [void](Collect-ProgramFile -SubPath "Windows Media Player\wmplayer.exe" -Category "builtin-apps" -Optional $true)
    [void](Collect-ProgramFile -SubPath "Windows Sidebar\sidebar.exe" -Category "builtin-apps" -Optional $true)

    # Windows Media Center (classic Win7 Ultimate feature)
    [void](Collect-SingleFile -SourcePath ([System.IO.Path]::Combine($WindowsDir, "ehome\ehshell.exe")) -RelDest "Windows\ehome\ehshell.exe" -Category "builtin-apps" -Optional $true)
    [void](Collect-SingleFile -SourcePath ([System.IO.Path]::Combine($WindowsDir, "ehome\ehres.dll")) -RelDest "Windows\ehome\ehres.dll" -Category "builtin-apps" -Optional $true)

    # Windows 7 Ultimate Branding (System Properties / Logon logo banners)
    [void](Collect-DirectoryTree -SourceRoot ([System.IO.Path]::Combine($WindowsDir, "Branding")) -RelRoot "Windows\Branding" -Category "branding" -Extensions @(".dll", ".mui") -Recurse $true)
} else {
    Write-Host "[2/8] 精简模式：跳过扩展系统库与内置工具" -ForegroundColor DarkGray
}

# === [3/8] Windows 7 Aero Visual Style & Theme Descriptors ===
Write-Host "[3/8] 正在采集 Aero 视觉样式 (aero.msstyles / shellstyle.dll / *.theme)..." -ForegroundColor Green

$ThemesRoot = [System.IO.Path]::Combine($WindowsDir, "Resources\Themes")
[void](Collect-SingleFile -SourcePath ([System.IO.Path]::Combine($ThemesRoot, "aero.theme")) -RelDest "Windows\Resources\Themes\aero.theme" -Category "aero-theme" -Optional $true)
[void](Collect-SingleFile -SourcePath ([System.IO.Path]::Combine($ThemesRoot, "Aero\aero.msstyles")) -RelDest "Windows\Resources\Themes\Aero\aero.msstyles" -Category "aero-theme")
[void](Collect-SingleFile -SourcePath ([System.IO.Path]::Combine($ThemesRoot, "Aero\Shell\NormalColor\shellstyle.dll")) -RelDest "Windows\Resources\Themes\Aero\Shell\NormalColor\shellstyle.dll" -Category "aero-theme" -Optional $true)

if ($Mode -ne "Minimal") {
    [void](Collect-DirectoryTree -SourceRoot $ThemesRoot -RelRoot "Windows\Resources\Themes" -Category "aero-theme" -Extensions @(".theme") -Recurse $false)
    # Regional MCT-CN China theme descriptor (Windows 7 zh-CN / Ultimate)
    $MctCnTheme = [System.IO.Path]::Combine($WindowsDir, "Globalization\MCT\MCT-CN\Theme\CN.theme")
    [void](Collect-SingleFile -SourcePath $MctCnTheme -RelDest "Windows\Globalization\MCT\MCT-CN\Theme\CN.theme" -Category "aero-theme" -Optional $true)
}

# === [4/8] System Cursors & Registry Exports ===
Write-Host "[4/8] 正在采集 Windows Aero 鼠标指针与注册表配色/指针方案..." -ForegroundColor Green

$CursorsDir = [System.IO.Path]::Combine($WindowsDir, "Cursors")
$curCount = Collect-DirectoryTree -SourceRoot $CursorsDir -RelRoot "Windows\Cursors" -Category "cursors" -Extensions @(".cur", ".ani") -Recurse $true

$RegOutDir = [System.IO.Path]::Combine($StagingDir, "Registry")
[void](New-Item -ItemType Directory -Path $RegOutDir -Force)

$RegExports = @(
    @{ Key = "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Control Panel\Cursors\Schemes"; File = "cursor-schemes-hklm.reg" },
    @{ Key = "HKCU\Control Panel\Cursors"; File = "cursors-hkcu.reg" },
    @{ Key = "HKCU\Software\Microsoft\Windows\DWM"; File = "dwm-aero-hkcu.reg" },
    @{ Key = "HKCU\Control Panel\Colors"; File = "classic-colors-hkcu.reg" }
)
$RegExe = [System.IO.Path]::Combine($System32Dir, "reg.exe")
if (-not (Test-Path -LiteralPath $RegExe)) { $RegExe = "reg.exe" }

foreach ($re in $RegExports) {
    $regFile = [System.IO.Path]::Combine($RegOutDir, $re.File)
    try {
        & $RegExe export $re.Key $regFile /y 2>$null | Out-Null
        if (Test-Path -LiteralPath $regFile -PathType Leaf) {
            $fi = New-Object System.IO.FileInfo($regFile)
            $rel = "Registry/" + $re.File
            $SeenRel[$rel.Replace("/", "\").ToLower()] = $true
            $script:TotalBytes += $fi.Length
            [void]$Collected.Add(@{
                category = "registry"
                relative = $rel
                size     = $fi.Length
                version  = ""
            })
        }
    } catch {}
}

# === [5/8] Desktop Gadgets & User Account Pictures ===
if ($Mode -ne "Minimal") {
    Write-Host "[5/8] 正在采集桌面小工具素材与默认用户头像..." -ForegroundColor Green

    $GadgetsDir = [System.IO.Path]::Combine($ProgramFilesDir, "Windows Sidebar\Gadgets")
    if (-not (Test-Path -LiteralPath $GadgetsDir) -and $ProgramFilesX86Dir) {
        $GadgetsDir = [System.IO.Path]::Combine($ProgramFilesX86Dir, "Windows Sidebar\Gadgets")
    }
    [void](Collect-DirectoryTree -SourceRoot $GadgetsDir -RelRoot "Program Files\Windows Sidebar\Gadgets" -Category "gadgets" -Extensions @(".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".xml", ".css") -Recurse $true)

    $AvatarDir = [System.IO.Path]::Combine($ProgramDataDir, "Microsoft\User Account Pictures")
    [void](Collect-DirectoryTree -SourceRoot $AvatarDir -RelRoot "ProgramData\Microsoft\User Account Pictures" -Category "avatars" -Extensions @(".bmp", ".png", ".jpg", ".jpeg") -Recurse $true)
} else {
    Write-Host "[5/8] 精简模式：跳过小工具与用户头像" -ForegroundColor DarkGray
}

# === [6/8] Wallpapers & Logon Background ===
Write-Host "[6/8] 正在采集默认壁纸与登录界面背景..." -ForegroundColor Green

$WallpaperRoot = [System.IO.Path]::Combine($WindowsDir, "Web\Wallpaper")
[void](Collect-SingleFile -SourcePath ([System.IO.Path]::Combine($WallpaperRoot, "Windows\img0.jpg")) -RelDest "Windows\Web\Wallpaper\Windows\img0.jpg" -Category "wallpapers" -Optional $true)
[void](Collect-SingleFile -SourcePath ([System.IO.Path]::Combine($System32Dir, "oobe\background.bmp")) -RelDest "Windows\System32\oobe\background.bmp" -Category "wallpapers" -Optional $true)
[void](Collect-DirectoryTree -SourceRoot ([System.IO.Path]::Combine($System32Dir, "oobe\info\backgrounds")) -RelRoot "Windows\System32\oobe\info\backgrounds" -Category "wallpapers" -Extensions @(".jpg", ".jpeg", ".png", ".bmp") -Recurse $true)

if ($Mode -eq "Full") {
    Write-Host "      完整模式：采集全部 Windows 7 主题壁纸（含 MCT-CN 中国主题）..." -ForegroundColor DarkCyan
    [void](Collect-DirectoryTree -SourceRoot $WallpaperRoot -RelRoot "Windows\Web\Wallpaper" -Category "wallpapers" -Extensions @(".jpg", ".jpeg", ".png", ".bmp") -Recurse $true)
    $MctCnWallpapers = [System.IO.Path]::Combine($WindowsDir, "Globalization\MCT\MCT-CN\Wallpaper")
    [void](Collect-DirectoryTree -SourceRoot $MctCnWallpapers -RelRoot "Windows\Globalization\MCT\MCT-CN\Wallpaper" -Category "wallpapers" -Extensions @(".jpg", ".jpeg", ".png", ".bmp") -Recurse $true)
}

# === [7/8] Optional System Sounds (Full Mode) & Fonts (-IncludeFonts) ===
if ($Mode -eq "Full") {
    Write-Host "[7/8] 完整模式：正在采集 Windows 7 系统音效 (Windows\Media)..." -ForegroundColor Green
    [void](Collect-DirectoryTree -SourceRoot ([System.IO.Path]::Combine($WindowsDir, "Media")) -RelRoot "Windows\Media" -Category "sounds" -Extensions @(".wav") -Recurse $true)
} else {
    Write-Host "[7/8] 标准/精简模式：跳过系统音效（如需采集请使用 Full 模式）" -ForegroundColor DarkGray
}

if ($IncludeFonts) {
    Write-Host "      正在采集 Segoe UI 字体参考..." -ForegroundColor DarkCyan
    $FontsDir = [System.IO.Path]::Combine($WindowsDir, "Fonts")
    $fontPatterns = @("segoeui*.ttf", "segoesc*.ttf", "seguisym.ttf", "segoeuib.ttf", "segoeuil.ttf", "segoeuiz.ttf", "segoeuii.ttf")
    foreach ($pat in $fontPatterns) {
        $fItems = @(Get-ChildItem -LiteralPath $FontsDir -Filter $pat -ErrorAction SilentlyContinue | Where-Object { -not $_.PSIsContainer })
        foreach ($fi in $fItems) {
            [void](Collect-SingleFile -SourcePath $fi.FullName -RelDest ([System.IO.Path]::Combine("Windows\Fonts", $fi.Name)) -Category "fonts" -Optional $true)
        }
    }
}

# ---------------------------------------------------------------------------
# 4. Write manifest.json & README-IMPORT.txt
# ---------------------------------------------------------------------------

$Sb = New-Object System.Text.StringBuilder
[void]$Sb.AppendLine("{")
[void]$Sb.AppendLine('  "schema_version": 1,')
[void]$Sb.AppendLine('  "collector": "Aero7-Glass Win7 Asset Collector",')
[void]$Sb.AppendLine(('  "collected_at": "{0}",' -f (Get-Date -Format "yyyy-MM-ddTHH:mm:ssK")))
[void]$Sb.AppendLine(('  "mode": "{0}",' -f (Escape-JsonString $Mode)))
[void]$Sb.AppendLine(('  "include_fonts": {0},' -f $(if ($IncludeFonts) { "true" } else { "false" })))
[void]$Sb.AppendLine('  "host": {')
[void]$Sb.AppendLine(('    "computer_name": "{0}",' -f (Escape-JsonString $ComputerName)))
[void]$Sb.AppendLine(('    "os_caption": "{0}",' -f (Escape-JsonString $OsCaption)))
[void]$Sb.AppendLine(('    "os_version": "{0}",' -f (Escape-JsonString $OsVersion)))
[void]$Sb.AppendLine(('    "os_build": "{0}",' -f (Escape-JsonString $OsBuild)))
[void]$Sb.AppendLine(('    "service_pack": "{0}",' -f (Escape-JsonString $OsSP)))
[void]$Sb.AppendLine(('    "architecture": "{0}",' -f (Escape-JsonString $OsArch)))
[void]$Sb.AppendLine(('    "ui_culture": "{0}"' -f (Escape-JsonString ([System.Globalization.CultureInfo]::CurrentUICulture.Name))))
[void]$Sb.AppendLine('  },')
[void]$Sb.AppendLine('  "summary": {')
[void]$Sb.AppendLine(('    "collected_count": {0},' -f $Collected.Count))
[void]$Sb.AppendLine(('    "total_bytes": {0},' -f $script:TotalBytes))
[void]$Sb.AppendLine(('    "missing_count": {0},' -f $Missing.Count))
[void]$Sb.AppendLine(('    "error_count": {0}' -f $Errors.Count))
[void]$Sb.AppendLine('  },')

[void]$Sb.AppendLine('  "files": [')
for ($i = 0; $i -lt $Collected.Count; $i++) {
    $c = $Collected[$i]
    $comma = if ($i -lt ($Collected.Count - 1)) { "," } else { "" }
    [void]$Sb.AppendLine(('    {{"category": "{0}", "path": "{1}", "size": {2}, "version": "{3}"}}{4}' -f `
        (Escape-JsonString $c.category),
        (Escape-JsonString $c.relative),
        $c.size,
        (Escape-JsonString $c.version),
        $comma))
}
[void]$Sb.AppendLine('  ],')

[void]$Sb.AppendLine('  "missing": [')
for ($i = 0; $i -lt $Missing.Count; $i++) {
    $m = $Missing[$i]
    $comma = if ($i -lt ($Missing.Count - 1)) { "," } else { "" }
    [void]$Sb.AppendLine(('    {{"category": "{0}", "path": "{1}", "source": "{2}"}}{3}' -f `
        (Escape-JsonString $m.category),
        (Escape-JsonString $m.relative),
        (Escape-JsonString $m.source),
        $comma))
}
[void]$Sb.AppendLine('  ],')

[void]$Sb.AppendLine('  "errors": [')
for ($i = 0; $i -lt $Errors.Count; $i++) {
    $e = $Errors[$i]
    $comma = if ($i -lt ($Errors.Count - 1)) { "," } else { "" }
    [void]$Sb.AppendLine(('    {{"category": "{0}", "path": "{1}", "reason": "{2}"}}{3}' -f `
        (Escape-JsonString $e.category),
        (Escape-JsonString $e.relative),
        (Escape-JsonString $e.reason),
        $comma))
}
[void]$Sb.AppendLine('  ]')
[void]$Sb.AppendLine("}")

Write-Utf8NoBom -Path ([System.IO.Path]::Combine($StagingDir, "manifest.json")) -Content $Sb.ToString()

$ReadmeText = @"
Aero7 Glass Suite - Windows 7 Reference Asset Pack
==================================================
Collected from : $OsCaption $OsSP ($OsArch, Build $OsBuild)
Collected at   : $(Get-Date -Format "yyyy-MM-dd HH:mm:ss")
Mode           : $Mode
Files          : $($Collected.Count) ($(Format-Bytes $script:TotalBytes))

How to import into GnomeTheme (on your dev machine)
---------------------------------------------------
Note: *.zip, extracted/, and local-assets/ are already gitignored in GnomeTheme.

1) Unpack and generate the offline browsable PNG reference gallery:
   python src/tools/import_win7_pack.py $PackBaseName.zip

   -> Raw Win7 files unpacked to : extracted/win7-ultimate/
   -> Visual HTML catalog        : extracted/win7-reference/index.html

2) (Optional) Also convert Win7 icons, Start Orb, Explorer nav-bar, tray icons
   & cursors directly into local-assets/ for BYOA builds:
   python src/tools/import_win7_pack.py $PackBaseName.zip --apply-byoa

   Or run win_asset_converter.py directly:
   python src/tools/win_asset_converter.py --source extracted/win7-ultimate
"@
Write-Utf8NoBom -Path ([System.IO.Path]::Combine($StagingDir, "README-IMPORT.txt")) -Content $ReadmeText

# ---------------------------------------------------------------------------
# 5. Package into Standard ZIP (3-Tier Zero-Dependency Engine for Win7)
# ---------------------------------------------------------------------------

Write-Host ("[8/8] 正在打包 {0} 个文件 ({1}) 到 ZIP 压缩包..." -f ($Collected.Count + 2), (Format-Bytes $script:TotalBytes)) -ForegroundColor Green

if (Test-Path -LiteralPath $ZipPath) {
    Remove-Item -LiteralPath $ZipPath -Force -ErrorAction SilentlyContinue
}

$ZipCreated = $false
$ZipEngine = ""

# Tier 1: .NET 4.5+ System.IO.Compression.ZipFile (fast native)
if (-not $ForcePureZip) {
    try {
        Add-Type -AssemblyName "System.IO.Compression.FileSystem" -ErrorAction Stop
        [System.IO.Compression.ZipFile]::CreateFromDirectory($StagingDir, $ZipPath)
        if (Test-Path -LiteralPath $ZipPath -PathType Leaf) {
            $ZipCreated = $true
            $ZipEngine = ".NET ZipFile"
        }
    } catch {
        $ZipCreated = $false
    }
}

# Tier 2: Pure C# 2.0 / .NET 2.0-3.5 DeflateStream ZIP Writer (works on stock Win7 RTM/SP1!)
if (-not $ZipCreated) {
    $PureZipCSharp = @'
using System;
using System.IO;
using System.IO.Compression;
using System.Text;
using System.Collections.Generic;

public static class Aero7Win7ZipBuilder
{
    private static readonly uint[] CrcTable = BuildCrcTable();

    private static uint[] BuildCrcTable()
    {
        uint[] table = new uint[256];
        for (uint i = 0; i < 256; i++)
        {
            uint c = i;
            for (int k = 0; k < 8; k++)
            {
                if ((c & 1) != 0)
                    c = 0xEDB88320U ^ (c >> 1);
                else
                    c >>= 1;
            }
            table[i] = c;
        }
        return table;
    }

    private static uint ComputeCrc32(byte[] data)
    {
        uint crc = 0xFFFFFFFFU;
        for (int i = 0; i < data.Length; i++)
        {
            crc = CrcTable[(crc ^ data[i]) & 0xFF] ^ (crc >> 8);
        }
        return crc ^ 0xFFFFFFFFU;
    }

    private static bool IsPreCompressed(string path)
    {
        string ext = Path.GetExtension(path);
        if (ext == null) return false;
        ext = ext.ToLowerInvariant();
        return ext == ".jpg" || ext == ".jpeg" || ext == ".png" || ext == ".gif"
            || ext == ".zip" || ext == ".cab" || ext == ".mp3" || ext == ".wma"
            || ext == ".wmv" || ext == ".mp4" || ext == ".7z" || ext == ".gz";
    }

    private static void ToDosDateTime(DateTime dt, out ushort dosTime, out ushort dosDate)
    {
        int year = dt.Year;
        if (year < 1980) year = 1980;
        if (year > 2107) year = 2107;
        dosTime = (ushort)((dt.Hour << 11) | (dt.Minute << 5) | (dt.Second / 2));
        dosDate = (ushort)(((year - 1980) << 9) | (dt.Month << 5) | dt.Day);
    }

    private sealed class EntryRecord
    {
        public byte[] NameBytes;
        public ushort Method;
        public ushort DosTime;
        public ushort DosDate;
        public uint Crc32;
        public uint CompSize;
        public uint RawSize;
        public uint LocalHeaderOffset;
    }

    public static int CreateFromDirectory(string sourceDir, string zipPath)
    {
        string root = Path.GetFullPath(sourceDir).TrimEnd('\\', '/');
        string[] files = Directory.GetFiles(root, "*", SearchOption.AllDirectories);
        Array.Sort(files, StringComparer.OrdinalIgnoreCase);

        List<EntryRecord> records = new List<EntryRecord>(files.Length);

        using (FileStream fs = new FileStream(zipPath, FileMode.Create, FileAccess.Write, FileShare.None))
        using (BinaryWriter bw = new BinaryWriter(fs))
        {
            for (int i = 0; i < files.Length; i++)
            {
                string filePath = files[i];
                string relPath = filePath.Substring(root.Length + 1).Replace('\\', '/');
                byte[] nameBytes = Encoding.UTF8.GetBytes(relPath);
                byte[] rawBytes = File.ReadAllBytes(filePath);
                uint crc = ComputeCrc32(rawBytes);

                ushort method = 0;
                byte[] payload = rawBytes;

                if (rawBytes.Length > 0 && !IsPreCompressed(filePath))
                {
                    using (MemoryStream ms = new MemoryStream())
                    {
                        using (DeflateStream ds = new DeflateStream(ms, CompressionMode.Compress, true))
                        {
                            ds.Write(rawBytes, 0, rawBytes.Length);
                        }
                        byte[] deflated = ms.ToArray();
                        if (deflated.Length < rawBytes.Length)
                        {
                            method = 8;
                            payload = deflated;
                        }
                    }
                }

                ushort dosTime;
                ushort dosDate;
                ToDosDateTime(File.GetLastWriteTime(filePath), out dosTime, out dosDate);

                long offset64 = fs.Position;
                if (offset64 > 0xFFFFFFFFL)
                {
                    throw new IOException("ZIP archive exceeded 4 GB standard ZIP limit.");
                }

                EntryRecord rec = new EntryRecord();
                rec.NameBytes = nameBytes;
                rec.Method = method;
                rec.DosTime = dosTime;
                rec.DosDate = dosDate;
                rec.Crc32 = crc;
                rec.CompSize = (uint)payload.Length;
                rec.RawSize = (uint)rawBytes.Length;
                rec.LocalHeaderOffset = (uint)offset64;
                records.Add(rec);

                // Local File Header
                bw.Write((uint)0x04034B50U);
                bw.Write((ushort)20);
                bw.Write((ushort)0x0800); // UTF-8 filename flag
                bw.Write(rec.Method);
                bw.Write(rec.DosTime);
                bw.Write(rec.DosDate);
                bw.Write(rec.Crc32);
                bw.Write(rec.CompSize);
                bw.Write(rec.RawSize);
                bw.Write((ushort)rec.NameBytes.Length);
                bw.Write((ushort)0);
                bw.Write(rec.NameBytes);
                bw.Write(payload);
            }

            long cdStart64 = fs.Position;
            if (cdStart64 > 0xFFFFFFFFL)
            {
                throw new IOException("ZIP central directory offset exceeded 4 GB limit.");
            }
            uint cdStart = (uint)cdStart64;

            for (int i = 0; i < records.Count; i++)
            {
                EntryRecord rec = records[i];
                // Central Directory File Header
                bw.Write((uint)0x02014B50U);
                bw.Write((ushort)20);
                bw.Write((ushort)20);
                bw.Write((ushort)0x0800); // UTF-8 filename flag
                bw.Write(rec.Method);
                bw.Write(rec.DosTime);
                bw.Write(rec.DosDate);
                bw.Write(rec.Crc32);
                bw.Write(rec.CompSize);
                bw.Write(rec.RawSize);
                bw.Write((ushort)rec.NameBytes.Length);
                bw.Write((ushort)0);
                bw.Write((ushort)0);
                bw.Write((ushort)0);
                bw.Write((ushort)0);
                bw.Write((uint)0);
                bw.Write(rec.LocalHeaderOffset);
                bw.Write(rec.NameBytes);
            }

            uint cdSize = (uint)(fs.Position - cdStart64);

            // End of Central Directory Record
            bw.Write((uint)0x06054B50U);
            bw.Write((ushort)0);
            bw.Write((ushort)0);
            bw.Write((ushort)records.Count);
            bw.Write((ushort)records.Count);
            bw.Write(cdSize);
            bw.Write(cdStart);
            bw.Write((ushort)0);
            bw.Flush();
        }

        return records.Count;
    }
}
'@
    try {
        $typeExists = $false
        foreach ($asm in [System.AppDomain]::CurrentDomain.GetAssemblies()) {
            try {
                if ($null -ne $asm.GetType("Aero7Win7ZipBuilder", $false)) {
                    $typeExists = $true
                    break
                }
            } catch {}
        }
        if (-not $typeExists) {
            Add-Type -TypeDefinition $PureZipCSharp -Language CSharp -ErrorAction Stop
        }
        $zipEntries = [Aero7Win7ZipBuilder]::CreateFromDirectory($StagingDir, $ZipPath)
        if ((Test-Path -LiteralPath $ZipPath -PathType Leaf) -and $zipEntries -gt 0) {
            $ZipCreated = $true
            $ZipEngine = "Pure .NET 2.0/3.5 DeflateStream ZIP"
        }
    } catch {
        Write-Host ("[警告] 内置 C# ZIP 打包器失败: {0}" -f $_.Exception.Message) -ForegroundColor Yellow
        $ZipCreated = $false
    }
}

# Tier 3: Fallback — keep staging directory if ZIP creation was blocked by policy
if ($ZipCreated) {
    if (-not $KeepStaging) {
        Remove-Item -LiteralPath $StagingDir -Recurse -Force -ErrorAction SilentlyContinue
    }
} else {
    Write-Host "[提示] 无法创建 ZIP 压缩包，已保留未压缩的采集文件夹，您可直接压缩或复制该目录。" -ForegroundColor Yellow
}

# ---------------------------------------------------------------------------
# 6. Summary Report
# ---------------------------------------------------------------------------

Write-Host ""
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  采集与打包完成！" -ForegroundColor Green
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host ("  已采集文件数 : {0} 个 (原始总大小: {1})" -f $Collected.Count, (Format-Bytes $script:TotalBytes))
if ($Missing.Count -gt 0) {
    Write-Host ("  未找到核心项 : {0} 个 (详情见 manifest.json)" -f $Missing.Count) -ForegroundColor Yellow
    foreach ($m in $Missing) {
        Write-Host ("    - {0}" -f $m.source) -ForegroundColor Yellow
    }
}
if ($Errors.Count -gt 0) {
    Write-Host ("  复制失败项   : {0} 个" -f $Errors.Count) -ForegroundColor Red
}

if ($ZipCreated) {
    $zipFi = New-Object System.IO.FileInfo($ZipPath)
    Write-Host ("  ZIP 压缩引擎 : {0}" -f $ZipEngine)
    Write-Host ("  生成压缩包   : {0} ({1})" -f $ZipPath, (Format-Bytes $zipFi.Length)) -ForegroundColor Yellow
    if ($KeepStaging) {
        Write-Host ("  保留临时目录 : {0}" -f $StagingDir)
    }
} else {
    Write-Host ("  输出文件夹   : {0}" -f $StagingDir) -ForegroundColor Yellow
}

Write-Host ""
Write-Host "  下一步（复制压缩包回 GnomeTheme 项目根目录后执行）：" -ForegroundColor Cyan
Write-Host ("    1) 解包并生成可视图标/素材索引网页：")
Write-Host ("       python src/tools/import_win7_pack.py {0}.zip" -f $PackBaseName) -ForegroundColor White
Write-Host ("    2) 如需同步生成本地 BYOA 主题资源（覆盖图标/指针/开始按钮/托盘）：")
Write-Host ("       python src/tools/import_win7_pack.py {0}.zip --apply-byoa" -f $PackBaseName) -ForegroundColor White
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host ""
