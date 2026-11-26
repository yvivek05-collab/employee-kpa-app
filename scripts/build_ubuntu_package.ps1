# Builds deploy\out\kpa-deploy.tar.gz: everything the Ubuntu server needs.
# Run from the project root after `npm run build` in frontend:
#     powershell -ExecutionPolicy Bypass -File scripts\build_ubuntu_package.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root 'deploy\out'
$stage = Join-Path $out 'kpa-deploy'
if (-not (Test-Path (Join-Path $root 'frontend\dist\index.html'))) {
  throw 'frontend\dist is missing. Run "npm run build" in the frontend folder first.'
}
# Refuse a stale build: any frontend source newer than the built index.html.
$built = (Get-Item (Join-Path $root 'frontend\dist\index.html')).LastWriteTime
$newer = Get-ChildItem (Join-Path $root 'frontend\src'), (Join-Path $root 'frontend\public') -Recurse -File | Where-Object { $_.LastWriteTime -gt $built } | Select-Object -First 3
if ($newer) {
  throw ('frontend\dist is older than the source (' + ($newer.Name -join ', ') + '). Run "npm run build" in the frontend folder first.')
}
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force -Confirm:$false }
New-Item -ItemType Directory -Force (Join-Path $stage 'backend') | Out-Null

Copy-Item (Join-Path $root 'deploy\ubuntu\*') $stage -Recurse
Copy-Item (Join-Path $root 'frontend\dist') (Join-Path $stage 'frontend') -Recurse
foreach ($item in 'app', 'migrations', 'alembic.ini', 'requirements.lock.txt', 'requirements.txt') {
  Copy-Item (Join-Path $root "backend\$item") (Join-Path $stage 'backend') -Recurse
}
Get-ChildItem $stage -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force -Confirm:$false

# Shell scripts must keep Unix line endings.
foreach ($file in Get-ChildItem $stage -File | Where-Object { $_.Extension -in '.sh', '.sql', '.service', '.conf' }) {
  $text = [IO.File]::ReadAllText($file.FullName) -replace "`r`n", "`n"
  [IO.File]::WriteAllText($file.FullName, $text, (New-Object System.Text.UTF8Encoding($false)))
}

$archive = Join-Path $out 'kpa-deploy.tar.gz'
if (Test-Path $archive) { Remove-Item $archive -Force -Confirm:$false }
tar.exe -czf $archive -C $out 'kpa-deploy'
if ($LASTEXITCODE -ne 0) { throw 'tar failed' }
$hash = (Get-FileHash $archive -Algorithm SHA256).Hash.ToLower()
"Package: $archive"
"Size:    $([math]::Round((Get-Item $archive).Length / 1MB, 1)) MB"
"SHA-256: $hash"
