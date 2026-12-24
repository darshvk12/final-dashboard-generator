# Sets up (first run) and starts the app at http://localhost:8000. -Open also opens it in your browser.
param([switch]$Open)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path server\.venv\Scripts\python.exe)) { python -m venv server\.venv }
& server\.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r server\requirements.txt
if ($LASTEXITCODE) { throw 'Installing the Python packages failed.' }
Push-Location web
if (-not (Test-Path node_modules)) { npm ci; if ($LASTEXITCODE) { throw 'Installing the web packages failed.' } }
npm run build
if ($LASTEXITCODE) { throw 'Building the web app failed.' }
Pop-Location
Set-Location server
if (-not $env:APP_URL) { $env:APP_URL = 'http://localhost:8000' }
$busy = try { (New-Object Net.Sockets.TcpClient).ConnectAsync('127.0.0.1', 8000).Wait(800) } catch { $false }
if ($busy) {
  Write-Host 'Something is already running at http://localhost:8000. If it is DashGen, just open that address.'
  if ($Open) { Start-Process http://localhost:8000 }
  exit
}
if ($Open) {
  # Opens the browser once the app answers.
  Start-Job { foreach ($i in 1..60) { try { Invoke-WebRequest http://127.0.0.1:8000/api/health -UseBasicParsing -TimeoutSec 2 | Out-Null; Start-Process http://localhost:8000; break } catch { Start-Sleep 1 } } } | Out-Null
}
Write-Host 'Open http://localhost:8000  (Ctrl+C to stop)'
& .venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
