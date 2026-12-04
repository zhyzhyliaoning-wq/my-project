param(
    [string]$Source = 'D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader',
    [string]$Dest = "$env:APPDATA\QGIS\QGIS3\profiles\default\python\plugins\zjTiandituTileDownloader"
)

$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $Dest | Out-Null

Copy-Item -Path (Join-Path $Source '*.py') -Destination $Dest -Force
Copy-Item -Path (Join-Path $Source 'metadata.txt') -Destination $Dest -Force
if (Test-Path (Join-Path $Source 'icon.png')) {
    Copy-Item -Path (Join-Path $Source 'icon.png') -Destination $Dest -Force
}

foreach ($sub in @('docs', 'test')) {
    $srcSub = Join-Path $Source $sub
    if (Test-Path $srcSub) {
        $dstSub = Join-Path $Dest $sub
        New-Item -ItemType Directory -Force -Path $dstSub | Out-Null
        Copy-Item -Path (Join-Path $srcSub '*') -Destination $dstSub -Recurse -Force
    }
}

Get-ChildItem -Path $Dest -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
Get-ChildItem -Path $Dest -Recurse -File -Filter '*.pyd' | Remove-Item -Force
Write-Output "Deployed to $Dest"
