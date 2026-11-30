# S24 Magnit-only production import

## Purpose and source boundary

This procedure adds the reviewed Magnit snapshot to a production S24 v2 database
that already contains the six committed retailer imports.

The workflow is intentionally separate from `tools/s24_production_import.py`.
It reads and validates only `magnit_products.json`; it does not require the
historical JSON files for Auchan, Globus, Dixy, Chizhik, Perekrestok, or
Pyaterochka to be present. Those six imports are checked directly in SQLite
against the approved filenames, SHA-256 values, source/committed record counts,
and stored per-retailer product, observation, identity-status, price, category,
asset, and identity-candidate counts.

The reviewed Magnit source contract is:

- 21,126 records with 21,126 unique non-empty string product IDs
- store code `992301`
- 21,126 confirmed products and observations
- 42,252 price observations (`price` and `old_price` kept separate)
- 0 category-path observations; category ID and slug remain source metadata
- 21,126 asset observations; 21,125 image candidates and one missing image
- no inferred currency or current/regular/promo price semantics
- no image downloads, asset verification, identity resolution, or legacy-table writes

## Preflight

Run from the repository root, using the approved Python interpreter. The
preflight checks the Magnit JSON, S24 schema v2, the six existing SQLite import
journals and their persisted row counts, the legacy database fingerprint,
SQLite integrity, and the expected WAL/user_version settings. It creates a
SQLite Backup API copy and verifies the backup. It does not write to the
production database.

PowerShell example:

```powershell
$ErrorActionPreference = "Stop"
$repo = "C:\Projects\AI\catalog-desk"
$python = "C:\Python311\python.exe"
$db = Join-Path $repo "pyaterochka_catalog_v9.sqlite3"
$source = "D:\Temp\catalog-desk"
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backupDir = Join-Path $repo "backups\s24_magnit_production_import"
$preflightReport = Join-Path $backupDir "magnit_preflight_$stamp.json"
$finalReport = Join-Path $backupDir "magnit_import_$stamp.json"

& $python (Join-Path $repo "tools\s24_magnit_production_import.py") preflight `
    --database $db `
    --source-dir $source `
    --backup-dir $backupDir `
    --report-out $preflightReport

if ($LASTEXITCODE -ne 0) {
    throw "Magnit preflight failed. Do not run apply."
}
```

The preflight report must show:

- `preflight_passed=true`
- `production_database_modified=false`
- exactly six existing committed imports matching the reviewed manifest
- zero Magnit rows before import
- backup `quick_check=ok` and zero foreign-key violations
- unchanged production database file/WAL state during preflight and backup

Do not proceed if any check fails. Keep the generated backup and report.

## Production apply

Apply is a separate, explicitly enabled command. Run it only after reviewing the
preflight report, confirming the backup SHA-256 and the six-retailer baseline,
and approving the specific report/backup pair.

```powershell
& $python (Join-Path $repo "tools\s24_magnit_production_import.py") apply `
    --database $db `
    --source-dir $source `
    --preflight-report $preflightReport `
    --report-out $finalReport `
    --apply

if ($LASTEXITCODE -ne 0) {
    throw "Magnit production apply failed; inspect the report and SQLite state."
}
```

Apply revalidates the Magnit source and backup, acquires a write transaction,
rechecks the six-retailer baseline, inserts only Magnit, verifies the persisted
Magnit data and final seven-retailer totals, confirms the legacy fingerprint and
SQLite integrity, then commits atomically. An exception before commit rolls
back the Magnit transaction. An exact already-completed Magnit import is
recognized as an idempotent no-op.

Expected post-import totals:

| S24 table | Expected rows |
|---|---:|
| Imports | 7 |
| Confirmed products | 174,000 |
| Observations | 180,884 |
| Identity candidates | 6,593 |
| Identity resolution events | 0 |
| Price observations | 809,935 |
| Category observations | 324,760 |
| Asset observations | 180,884 |

The six existing import journal rows, product identities, observations, prices,
categories, assets, candidates, and all legacy tables must remain unchanged.
