[CmdletBinding()] param([ValidateSet('start', 'stop', 'status')][string]$Action = 'start', [int]$Port = 9000, [switch]$NoBrowser)
# 조각보 켜기·끄기 (설치판). install.ps1 이 만든 .venv 의 Python 으로 서버(:Port)와 디스패처를 띄운다.
# 화면은 서버가 직접 낸다(virtual-office/dist) — Node 는 필요 없다.
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path $here '.venv\Scripts\python.exe'
$logs = Join-Path $here 'logs'

function Get-Mine([string]$what) {
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine -like "*$what*" -and $_.ExecutablePath -like "$here*" }
}
function Test-Up {
    try { (Invoke-WebRequest "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { $false }
}

if ($Action -eq 'status') {
    Write-Host ("  서버(:$Port)  : " + $(if (Test-Up) { '켜짐' } else { '꺼짐' }))
    Write-Host ("  디스패처     : " + $(if (Get-Mine 'run.py dispatch') { '켜짐' } else { '꺼짐' }))
    exit 0
}
if ($Action -eq 'stop') {
    @(Get-Mine 'server.py') + @(Get-Mine 'run.py dispatch') | Where-Object { $_ } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Host '  조각보를 껐습니다.'
    exit 0
}

if (-not (Test-Path $py)) { Write-Host '  먼저 install.ps1 을 실행해 주세요.'; exit 1 }
New-Item -ItemType Directory -Force $logs | Out-Null
$env:PYTHONIOENCODING = 'utf-8'; $env:PYTHONUTF8 = '1'; $env:API_PORT = "$Port"
if (-not (Get-Mine 'server.py')) {
    Start-Process $py -ArgumentList '-u', 'server.py' -WorkingDirectory $here -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logs 'server.log') -RedirectStandardError (Join-Path $logs 'server.err.log')
}
if (-not (Get-Mine 'run.py dispatch')) {
    Start-Process $py -ArgumentList '-u', 'run.py', 'dispatch', 'daemon' -WorkingDirectory $here -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logs 'dispatch.log') -RedirectStandardError (Join-Path $logs 'dispatch.err.log')
}
$ok = $false
for ($i = 0; $i -lt 40; $i++) { if (Test-Up) { $ok = $true; break }; Start-Sleep -Milliseconds 750 }
if (-not $ok) { Write-Host "  서버가 30초 안에 뜨지 않았습니다. logs\server.err.log 를 보세요."; exit 1 }
Write-Host "  조각보가 켜졌습니다: http://127.0.0.1:$Port"
if (-not $NoBrowser) { Start-Process "http://127.0.0.1:$Port" }
