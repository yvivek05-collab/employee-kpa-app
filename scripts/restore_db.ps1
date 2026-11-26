<#
.SYNOPSIS
  Restore a KPA backup into an EMPTY database (for restore drills or disaster recovery).
.DESCRIPTION
  Verifies the SHA-256 checksum, refuses to restore into a database that already has
  tables, then runs pg_restore. Run Alembic afterwards: python -m alembic upgrade head.
.EXAMPLE
  $env:PGPASSWORD = '<owner password>'
  .\scripts\restore_db.ps1 -File D:\kpa-backups\kpa-kpa-20261110-020000.dump -Database kpa_restore_test -User kpa_owner
#>
param(
  [Parameter(Mandatory = $true)][string]$File,
  [Parameter(Mandatory = $true)][string]$Database,
  [string]$DbHost = "127.0.0.1",
  [int]$Port = 5432,
  [string]$User = "kpa",
  [string]$PgBin = "C:\Program Files\PostgreSQL\18\bin"
)
$ErrorActionPreference = "Stop"
$expected = ((Get-Content "$File.sha256") -split "\s+")[0]
if ((Get-FileHash $File -Algorithm SHA256).Hash -ne $expected) { throw "Checksum mismatch; the backup is damaged." }
$tables = & (Join-Path $PgBin "psql.exe") -h $DbHost -p $Port -U $User -d $Database -tAc "select count(*) from information_schema.tables where table_schema='public'"
if ($LASTEXITCODE -ne 0) { throw "Cannot connect to $Database" }
if ([int]$tables -gt 0) { throw "Database $Database is not empty ($tables tables). Restore only into a new, empty database." }
& (Join-Path $PgBin "pg_restore.exe") -h $DbHost -p $Port -U $User -d $Database --no-owner --exit-on-error $File
if ($LASTEXITCODE -ne 0) { throw "pg_restore failed with exit code $LASTEXITCODE" }
Write-Output "Restored $File into $Database. Next: run 'python -m alembic upgrade head' and verify row counts."
