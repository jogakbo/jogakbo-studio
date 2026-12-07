param(
    [string]$AfterburnerDir = "C:\Program Files (x86)\MSI Afterburner",
    [int]$FanPercent = 70,
    [switch]$Uninstall
)
# Jogakbo GPU guard - one-time admin installer (2026-12-07).
#
# Run ONCE from an elevated PowerShell (right click > Run as administrator):
#   powershell -ExecutionPolicy Bypass -File D:\jogakbo\studio\scripts\install-gpu-guard.ps1
#
# What it does
#   1. MSI Afterburner GPU profile file: adds
#        [Profile2] = Profile1 values, fan MANUAL at 70 %
#        [Profile3] = Profile1 values, fan AUTO
#      (a backup copy of the .cfg is kept next to it as .bak-gpuguard)
#   2. Registers two scheduled tasks that run with highest privileges, so the
#      non-admin watcher (gpu_guard.py) can trigger them with "schtasks /Run":
#        "Jogakbo GPU Fan 70"   -> MSIAfterburner.exe -Profile2
#        "Jogakbo GPU Fan Auto" -> MSIAfterburner.exe -Profile3
#   3. Runs "Fan Auto" once, so Afterburner is known to start.
#
# -Uninstall removes the two tasks (the cfg backup stays).
# ASCII only on purpose: Windows PowerShell 5.1 misreads UTF-8 without BOM.

$ErrorActionPreference = "Stop"
$TaskFan = "Jogakbo GPU Fan 70"
$TaskAuto = "Jogakbo GPU Fan Auto"

$id = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "Please run this from an ADMIN PowerShell (Run as administrator)." -ForegroundColor Red
    exit 1
}

if ($Uninstall) {
    foreach ($t in @($TaskFan, $TaskAuto)) {
        if (Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $t -Confirm:$false
            Write-Host "removed task: $t"
        }
    }
    exit 0
}

$exe = Join-Path $AfterburnerDir "MSIAfterburner.exe"
if (-not (Test-Path $exe)) { Write-Host "MSIAfterburner.exe not found: $exe" -ForegroundColor Red; exit 1 }

if (Get-Process -Name MSIAfterburner -ErrorAction SilentlyContinue) {
    Write-Host "MSI Afterburner is running. Close it (tray icon > Exit) and run this again," -ForegroundColor Yellow
    Write-Host "otherwise it may overwrite the profile file when it exits." -ForegroundColor Yellow
    exit 1
}

# ---- 1. profiles -----------------------------------------------------------
$cfg = Get-ChildItem (Join-Path $AfterburnerDir "Profiles") -Filter "VEN_10DE*.cfg" | Select-Object -First 1
if (-not $cfg) { Write-Host "No NVIDIA profile .cfg in Profiles folder." -ForegroundColor Red; exit 1 }
$bak = $cfg.FullName + ".bak-gpuguard"
if (-not (Test-Path $bak)) { Copy-Item $cfg.FullName $bak }

$lines = Get-Content $cfg.FullName

# split into sections, keeping order
$sections = [ordered]@{}
$cur = ""
$sections[$cur] = New-Object System.Collections.ArrayList
foreach ($l in $lines) {
    if ($l -match '^\[(.+)\]$') {
        $cur = $Matches[1]
        $sections[$cur] = New-Object System.Collections.ArrayList
    } else {
        [void]$sections[$cur].Add($l)
    }
}

$src = $null
foreach ($name in @("Profile1", "Defaults")) {
    if ($sections.Contains($name)) { $src = $sections[$name]; break }
}
if (-not $src) { Write-Host "Neither [Profile1] nor [Defaults] found in $($cfg.Name)" -ForegroundColor Red; exit 1 }

function New-FanSection($body, $mode, $speed) {
    $out = New-Object System.Collections.ArrayList
    foreach ($l in $body) {
        if ($l -match '^FanMode=') { [void]$out.Add("FanMode=$mode") }
        elseif ($l -match '^FanSpeed=') { [void]$out.Add("FanSpeed=$speed") }
        else { [void]$out.Add($l) }
    }
    return ,$out
}

# Afterburner: FanMode=1 is AUTO ([Defaults] ships with 1), FanMode=0 is MANUAL.
$sections["Profile2"] = New-FanSection $src 0 $FanPercent
$sections["Profile3"] = New-FanSection $src 1 41

$out = New-Object System.Collections.ArrayList
foreach ($k in $sections.Keys) {
    if ($k -ne "") { [void]$out.Add("[$k]") }
    foreach ($l in $sections[$k]) { [void]$out.Add($l) }
}
Set-Content -Path $cfg.FullName -Value $out -Encoding ASCII
Write-Host "profiles written: $($cfg.Name)  (Profile2 = fan $FanPercent% manual, Profile3 = fan auto; backup: .bak-gpuguard)"

# ---- 2. tasks ----------------------------------------------------------------
$user = "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -MultipleInstances IgnoreNew

foreach ($pair in @(@($TaskFan, "-Profile2"), @($TaskAuto, "-Profile3"))) {
    $action = New-ScheduledTaskAction -Execute $exe -Argument $pair[1] -WorkingDirectory $AfterburnerDir
    Register-ScheduledTask -TaskName $pair[0] -Action $action -Principal $principal -Settings $settings `
        -Description "Jogakbo GPU guard (studio/scripts/gpu_guard.py) - MSI Afterburner $($pair[1])" -Force | Out-Null
    Write-Host "task registered: $($pair[0])  ->  MSIAfterburner.exe $($pair[1])"
}

# ---- 3. smoke test -----------------------------------------------------------
Start-ScheduledTask -TaskName $TaskAuto
Start-Sleep -Seconds 8
if (Get-Process -Name MSIAfterburner -ErrorAction SilentlyContinue) {
    Write-Host "OK - Afterburner started via '$TaskAuto'." -ForegroundColor Green
    Write-Host "Check once in the Afterburner window: profile 2 = fan $FanPercent% (manual), profile 3 = fan Auto."
} else {
    Write-Host "Afterburner did not start from the task - tell Claude." -ForegroundColor Yellow
}
