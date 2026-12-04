param(
    [int]$Port = 8767,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$db = Join-Path $PSScriptRoot "pyaterochka_catalog_v9.sqlite3"
if (-not (Test-Path -LiteralPath $db -PathType Leaf)) {
    Write-Error "Не найдена база S24: $db"
    exit 1
}

$serverArgs = @(
    ".\catalog_ui_server_v14.py",
    "--database", $db,
    "--profile-key", "s24",
    "--profile-name", "S24",
    "--port", "$Port"
)
if ($NoBrowser) { $serverArgs += "--no-browser" }

Write-Host "Профиль S24: $db"
Write-Host "Адрес: http://127.0.0.1:$Port/"
& python @serverArgs
exit $LASTEXITCODE
