<#
.SYNOPSIS
  Back up the KPA database, including all evidence files (stored in PostgreSQL).
.DESCRIPTION
  Writes a compressed custom-format dump (pg_dump -Fc) plus a SHA-256 checksum file,
  then removes dumps older than -KeepDays. Schedule it with Windows Task Scheduler.
  Credentials come from the environment (PGPASSWORD or a pgpass file), never arguments.
.EXAMPLE
  $env:PGPASSWORD = '<from your secret store>'
  .\scripts\backup_db.ps1 -DbHost db.internal -Port 5432 -User kpa_backup -Database kpa -OutDir D:\kpa-backups
#>
param(
  [string]$DbHost = "127.0.0.1",
  [int]$Port = 5432,
  [string]$User = "kpa",
  [string]$Database = "kpa",
  [Parameter(Mandatory = $true)][string]$OutDir,
  [int]$KeepDays = 30,
  [string]$PgBin = "C:\Program Files\PostgreSQL\18\bin"
)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$file = Join-Path $OutDir "kpa-$Database-$stamp.dump"
& (Join-Path $PgBin "pg_dump.exe") -h $DbHost -p $Port -U $User -d $Database -Fc --no-owner -f $file
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }
# Verify the archive is readable before trusting it.
& (Join-Path $PgBin "pg_restore.exe") --list $file | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Backup archive could not be read: $file" }
$hash = (Get-FileHash $file -Algorithm SHA256).Hash
Set-Content -Path "$file.sha256" -Value "$hash  $(Split-Path $file -Leaf)" -Encoding ascii
Get-ChildItem $OutDir -Filter "kpa-$Database-*.dump*" |
  Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) } |
  Remove-Item -Force
Write-Output "Backup written: $file ($([Math]::Round((Get-Item $file).Length / 1MB, 2)) MB, SHA-256 $hash)"
