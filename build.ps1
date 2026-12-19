# build.ps1 - 构建 Index-Translate 开箱即用 Windows 安装器
# 用法: powershell -ExecutionPolicy Bypass -File build.ps1 [-Version 1.0.0]
param(
    [string]$Version = "1.1.0",
    [string]$Iscc = "",
    [string]$OutDir = ""
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
if (-not $Iscc) {
    $candidates = @(
        "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe",
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )
    $Iscc = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (-not $Iscc -or -not (Test-Path -LiteralPath $Iscc)) { throw "ISCC.exe not found. Install Inno Setup 6 first." }
if (-not (Test-Path (Join-Path $root "runtime\python\pythonw.exe"))) { throw "runtime\python missing." }
$iconDirs = "assets\icons\v2\ico"
$requiredIcons = @("app","gui","cli","service-start","service-stop","self-check","config","uninstall","tray-running","tray-stopped") | ForEach-Object { "$iconDirs\$_.ico" }
foreach ($f in @("app\proxy_nogui.py","app\inference\llm\call_api.py","tools\itproxy.py","tools\settings_store.py","tools\tray_win.py","tools\translate_cli.py","tools\translator_ui.py","tools\first_run.py","README_INSTALL.md","LICENSE") + $requiredIcons) {
    if (-not (Test-Path (Join-Path $root $f))) { throw "missing required file: $f" }
}

$iss = Join-Path $root "installer\IndexTranslate.iss"
$localIsl = Join-Path $root "installer\ChineseSimplified.isl"
if (-not (Test-Path -LiteralPath $localIsl)) {
    throw "missing bundled language file: $localIsl (official Inno Setup ChineseSimplified.isl)"
}
$defines = @("/DAppVersion=$Version")
Write-Host "[i] using bundled installer\ChineseSimplified.isl"
$out = Join-Path $root "dist\Index-Translate-Setup-$Version.exe"
if ($OutDir) {
    $outDirPath = [IO.Path]::GetFullPath($OutDir)
    New-Item -ItemType Directory -Force -Path $outDirPath | Out-Null
    $defines += "/O$outDirPath"
    $out = Join-Path $outDirPath "Index-Translate-Setup-$Version.exe"
}

& $Iscc @defines $iss
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }
if (-not (Test-Path -LiteralPath $out)) { throw "expected installer not found: $out" }
$item = Get-Item -LiteralPath $out
Write-Host ("[ok] built {0} ({1:N2} MB)" -f $item.FullName, ($item.Length / 1MB))
