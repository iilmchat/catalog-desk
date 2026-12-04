param(
    [int]$Port = 8768,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$db = Join-Path $PSScriptRoot "pyaterochka_catalog_v9.grocery_9chains_20261204.sqlite3"
if (-not (Test-Path -LiteralPath $db -PathType Leaf)) {
    Write-Error "Не найдена база Grocery — 9 сетей: $db"
    exit 1
}

$serverArgs = @(
    ".\catalog_ui_server_v14.py",
    "--database", $db,
    "--profile-key", "grocery_9chains",
    "--profile-name", "Grocery — 9 сетей",
    "--port", "$Port",
    "--read-only"
)
if ($NoBrowser) { $serverArgs += "--no-browser" }

Write-Host "Профиль Grocery — 9 сетей: $db"
Write-Host "Адрес: http://127.0.0.1:$Port/"
& python @serverArgs
exit $LASTEXITCODE
