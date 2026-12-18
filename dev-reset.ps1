<#
.SYNOPSIS
    Reset this wheel's Index-Translate test state back to a clean machine.

.DESCRIPTION
    Development/UAT helper only. It removes:
      1. The per-user IndexTranslate installation (using its own uninstaller).
      2. Leftover install directory files after that uninstaller finishes.
      3. The user data directory %LOCALAPPDATA%\IndexTranslate
         (logs, config snapshot, PID, welcome, settings).
      4. The external release staging directory %LOCALAPPDATA%\IndexTranslate-Release
         (test-built installer copy and its logs).

    The project source tree is never deleted. By default it also tries, best effort,
    to remove the two empty test directories created during diagnosis in %TEMP%.
    The workspace diagnostic directory _p0_diag and tools\step-recordings are left alone.

.PARAMETER KeepRelease
    Keep %LOCALAPPDATA%\IndexTranslate-Release (so the clean candidate exe can be
    re-used without rebuilding). The default is to remove the whole staging dir.

.PARAMETER KeepData
    Keep the user data directory %LOCALAPPDATA%\IndexTranslate.

.PARAMETER StopOnly
    Only stop the installed proxy (if present) and exit. Does not uninstall or delete.

.PARAMETER WhatIf
    Print the actions that would be taken; do not modify anything.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File dev-reset.ps1
    Full reset to pre-install state, including external staging dir.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File dev-reset.ps1 -KeepRelease
    Uninstall and clear data, but keep the clean candidate for immediate retesting.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File dev-reset.ps1 -WhatIf
    Dry-run; show what would be removed.

.NOTES
    Requires interactive user context (no administrator elevation).
    Does not use Recycle Bin; deletion here is deliberate for disposable test state.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [switch]$KeepRelease,
    [switch]$KeepData,
    [switch]$StopOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$local = $env:LOCALAPPDATA
if (-not $local) { throw 'LOCALAPPDATA is not set.' }

$instDir = Join-Path $local 'Programs\IndexTranslate'
$dataDir = Join-Path $local 'IndexTranslate'
$releaseDir = Join-Path $local 'IndexTranslate-Release'
$uninstaller = Join-Path $instDir 'unins000.exe'

function Remove-DirStrict {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    $resolved = (Resolve-Path -LiteralPath $Path).Path
    # Only ever delete the three exact local test locations, never a caller-supplied path.
    $allowed = @($instDir, $dataDir, $releaseDir) | ForEach-Object { $_.TrimEnd('\') }
    $normalized = $resolved.TrimEnd('\')
    if ($allowed -notcontains $normalized) { throw "Refusing to remove unexpected path: $resolved" }
    $item = Get-Item -LiteralPath $resolved -Force
    if ($item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Refusing to recurse into a reparse point: $resolved"
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force -ErrorAction Stop
    return $true
}

function Stop-InstalledProxy {
    $python = Join-Path $instDir 'runtime\python\python.exe'
    $controller = Join-Path $instDir 'tools\itproxy.py'
    if ((Test-Path -LiteralPath $python) -and (Test-Path -LiteralPath $controller)) {
        # -Init: before any cleanup, use the installed controller's stop.
        if (-not $WhatIfPreference) {
            & $python $controller stop 2>$null | Out-Null
        } else {
            Write-Host "[WhatIf] Would run: `"$python`" `"$controller`" stop"
        }
    }
    # Belt-and-braces: only kill pythonw/python processes whose executable/script is under
    # the per-user install dir. Never sweep unrelated Python processes.
    if (-not $WhatIfPreference) {
        Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue |
            Where-Object {
                $_.ExecutablePath -and $_.ExecutablePath.StartsWith($instDir, [StringComparison]::OrdinalIgnoreCase)
            } | ForEach-Object {
                Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
            }
    }
}

Write-Host "== Index-Translate dev reset =="
Write-Host "install : $instDir"
Write-Host "data    : $dataDir"
Write-Host "release : $releaseDir"
Write-Host ""

if ($StopOnly) {
    Stop-InstalledProxy
    Write-Host '[ok] StopOnly: installed proxy stopped (if it was running).'
    return
}

if ($WhatIfPreference) {
    Write-Host '[WhatIf] Would stop the installed proxy if present.'
    Write-Host '[WhatIf] Would run the installed uninstaller silently if present.'
    Write-Host "[WhatIf] Would remove install dir leftovers: $instDir"
    if (-not $KeepData) { Write-Host "[WhatIf] Would remove data dir: $dataDir" } else { Write-Host "[WhatIf] KeepData: $dataDir" }
    if (-not $KeepRelease) { Write-Host "[WhatIf] Would remove release staging dir: $releaseDir" } else { Write-Host "[WhatIf] KeepRelease: $releaseDir" }
    return
}

if ($PSCmdlet.ShouldProcess($instDir, 'Stop service and uninstall Index-Translate')) {
    Stop-InstalledProxy
    if (Test-Path -LiteralPath $uninstaller) {
        $p = Start-Process -FilePath $uninstaller -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -WorkingDirectory $instDir -Wait -PassThru
        Write-Host ("[ok] uninstaller exit={0}" -f $p.ExitCode)
    }
    # Wait for the uninstaller/self-copied helper to finish releasing runtime files.
    $deadline = (Get-Date).AddSeconds(45)
    while ((Test-Path -LiteralPath $instDir) -and (Get-Date) -lt $deadline) {
        if (-not (Get-Process -Name 'unins000' -ErrorAction SilentlyContinue)) { break }
        Start-Sleep -Milliseconds 500
    }
    if (Test-Path -LiteralPath $instDir) {
        # If the official uninstaller has already removed itself, any remaining files are
        # uninstaller leftovers locked for a moment or not tracked by its log.
        Remove-DirStrict -Path $instDir | Out-Null
        if (Test-Path -LiteralPath $instDir) { throw "Could not fully remove install dir: $instDir" }
        Write-Host "[ok] removed install dir leftovers: $instDir"
    } else {
        Write-Host "[ok] install dir removed: $instDir"
    }
}

if (-not $KeepData) {
    if ($PSCmdlet.ShouldProcess($dataDir, 'Remove IndexTranslate user data')) {
        if (Remove-DirStrict -Path $dataDir) { Write-Host "[ok] removed data dir: $dataDir" }
        else { Write-Host "[i] data dir already absent: $dataDir" }
    }
}

if (-not $KeepRelease) {
    if ($PSCmdlet.ShouldProcess($releaseDir, 'Remove external release staging directory')) {
        if (Remove-DirStrict -Path $releaseDir) { Write-Host "[ok] removed release staging dir: $releaseDir" }
        else { Write-Host "[i] release staging dir already absent: $releaseDir" }
    }
}

# Optional cleanup of the two empty diagnostic dirs created in %TEMP% this session.
# They are test artifacts only; if locked by another process, leave them and report.
foreach ($n in @('is-3B164FD1A9.tmp', 'is-41AE670094.tmp')) {
    $p = Join-Path ([IO.Path]::GetTempPath()) $n
    if (Test-Path -LiteralPath $p) {
        try {
            if (@(Get-ChildItem -LiteralPath $p -Force -ErrorAction SilentlyContinue).Count -eq 0) {
                Remove-Item -LiteralPath $p -Force -ErrorAction Stop
                Write-Host "[ok] removed empty diagnostic temp dir: $p"
            }
        } catch {
            Write-Host "[warn] could not remove diagnostic temp dir: $p ($($_.Exception.Message))"
        }
    }
}

Write-Host ''
Write-Host '== final state =='
$pyProcs = @(Get-Process -Name python, pythonw -ErrorAction SilentlyContinue | Where-Object {
    try { $_.Path -and $_.Path.StartsWith($instDir, [StringComparison]::OrdinalIgnoreCase) } catch { $false }
})
$listeners = @(Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue)
$runKey = Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -ErrorAction SilentlyContinue
$run = if ($runKey -and $runKey.PSObject.Properties['IndexTranslateProxy']) { $runKey.IndexTranslateProxy } else { $null }
$userPath = (Get-ItemProperty -Path 'HKCU:\Environment' -ErrorAction SilentlyContinue).Path
$pathEntries = @((($userPath -as [string]) -split ';') | Where-Object { $_ -and $_ -match 'Index.?Translate' })
$desk = @(Get-ChildItem -LiteralPath ([Environment]::GetFolderPath('Desktop')) -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '翻译图形界面|命令行翻译|启动翻译服务' })
Write-Host ("install dir exists : {0}" -f (Test-Path -LiteralPath $instDir))
Write-Host ("data dir exists    : {0}" -f (Test-Path -LiteralPath $dataDir))
Write-Host ("release stage exists: {0}" -f (Test-Path -LiteralPath $releaseDir))
Write-Host ("installed python procs: {0}" -f $pyProcs.Count)
Write-Host ("port 8080 listeners : {0}" -f $listeners.Count)
Write-Host ("HKCU Run item       : {0}" -f $(if ($run) { 'present' } else { 'absent' }))
Write-Host ("HKCU PATH entries   : {0}" -f $pathEntries.Count)
Write-Host ("desktop shortcuts   : {0}" -f $desk.Count)
if ($pyProcs.Count -gt 0 -or $listeners.Count -gt 0 -or $run -or $pathEntries.Count -gt 0 -or (Test-Path -LiteralPath $instDir)) {
    Write-Warning 'Reset left some installation artifacts; inspect the final state above.'
    exit 1
}
Write-Host '[ok] machine is back to pre-install test state.'
