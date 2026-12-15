# Scheduled update: fetch new results, fixtures and player data, re-run the forecasts, publish to app/data.
# A league whose refresh or checks fail keeps its last verified forecast, marked out of date.
# Each run writes data/logs/update_<date>_<time>.log; logs older than 30 days are deleted.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$logs = Join-Path $root "data\logs"
New-Item -ItemType Directory -Force $logs | Out-Null
$log = Join-Path $logs ("update_{0}.log" -f (Get-Date -Format "yyyy-MM-dd_HHmm"))

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = "C:\Users\shasw\AppData\Local\Programs\Python\Python311\python.exe" }

"Update started $(Get-Date -Format o) using $python" | Out-File $log -Encoding utf8
$env:PYTHONIOENCODING = "utf-8"
& $python -m scripts.refresh_all *>&1 | Out-File $log -Append -Encoding utf8
$code = $LASTEXITCODE
"Update finished $(Get-Date -Format o), exit code $code (0 = every league refreshed and passed its checks)" | Out-File $log -Append -Encoding utf8

Get-ChildItem $logs -Filter "update_*.log" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } | Remove-Item -Force
exit $code
