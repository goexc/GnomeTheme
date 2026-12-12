<#
.SYNOPSIS
  Fast unit test, compile check, and AST outline helper for standalone potplayer-linux/.
.EXAMPLE
  powershell -File .agents/skills/potplayer-linux-dev/scripts/potplayer_check.ps1 -Action test
  powershell -File .agents/skills/potplayer-linux-dev/scripts/potplayer_check.ps1 -Action outline -Filter "playlist"
#>
[CmdletBinding()]
param(
    [ValidateSet("test", "compile", "outline")]
    [string]$Action = "test",

    [string]$File = "potplayer-linux/src/potplayer/ui/main_window.py",
    [string]$Filter = "",
    [switch]$VerboseTests
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")).Path
$PotRoot = Join-Path $RepoRoot "potplayer-linux"

switch ($Action) {
    "test" {
        $argsList = @("-m", "unittest", "discover", "-s", (Join-Path $PotRoot "tests"), "-t", $PotRoot)
        if ($VerboseTests) { $argsList += "-v" }
        & python @argsList
        exit $LASTEXITCODE
    }

    "compile" {
        $pyFiles = Get-ChildItem -Recurse -File (Join-Path $PotRoot "src") -Filter "*.py" | Where-Object { $_.FullName -notmatch "__pycache__" }
        $fail = 0
        foreach ($f in $pyFiles) {
            & python -m py_compile $f.FullName
            if ($LASTEXITCODE -ne 0) { $fail++ }
        }
        if ($fail -eq 0) {
            Write-Host "[OK] potplayer-linux py_compile passed ($($pyFiles.Count) files)"
            exit 0
        }
        exit 1
    }

    "outline" {
        $outlineScript = Join-Path $RepoRoot ".agents\skills\aero7-gtk4-apps\scripts\py_outline.py"
        $argsList = @($outlineScript, $File)
        if ($Filter) { $argsList += @("--filter", $Filter) }
        & python @argsList
        exit $LASTEXITCODE
    }
}
