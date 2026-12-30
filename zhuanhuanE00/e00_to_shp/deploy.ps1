# e00_to_shp deploy script: copy runtime files only, clean caches and .pyd.
# NOTE: keep this file ASCII-only - Windows PowerShell 5.1 reads .ps1 as ANSI without BOM.
# Usage: powershell -ExecutionPolicy Bypass -File deploy.ps1 [-Dest <path>]
param([string]$Dest = "")

$ErrorActionPreference = "Stop"

$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Dest) {
    $Dest = Join-Path $env:APPDATA "QGIS\QGIS3\profiles\default\python\plugins\e00_to_shp"
}
if ((Resolve-Path $Src).Path.TrimEnd('\') -ieq $Dest.TrimEnd('\')) {
    throw "Source and destination are the same directory; refusing to deploy."
}

New-Item -ItemType Directory -Force -Path $Dest | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "docs") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "test") | Out-Null

# 1. runtime code and metadata
Copy-Item (Join-Path $Src "*.py") $Dest -Force
Copy-Item (Join-Path $Src "metadata.txt") $Dest -Force
Copy-Item (Join-Path $Src "icon.png") $Dest -Force -ErrorAction SilentlyContinue

# 2. docs (keep relative structure under docs/)
$docsSrc = Join-Path $Src "docs"
if (Test-Path $docsSrc) {
    Get-ChildItem $docsSrc -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($Src.Length + 1)
        $target = Join-Path $Dest $rel
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
        Copy-Item $_.FullName $target -Force
    }
}

# 3. test scripts
$testSrc = Join-Path $Src "test"
if (Test-Path $testSrc) {
    Copy-Item (Join-Path $testSrc "*.py") (Join-Path $Dest "test") -Force -ErrorAction SilentlyContinue
}

# 4. clean caches and old compiled artifacts
Get-ChildItem $Dest -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem $Dest -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Extension -in ".pyc", ".pyd" } |
    Remove-Item -Force -ErrorAction SilentlyContinue

# 5. gate: pure .py plugin must not contain .pyd
$pyd = Get-ChildItem $Dest -Recurse -File -Filter "*.pyd" -ErrorAction SilentlyContinue
if ($pyd) { throw "ERROR: .pyd found in deployed directory" }

Write-Host ("Deployed -> " + $Dest)
