[CmdletBinding()] param([switch]$NoOllama, [switch]$NoShortcut, [switch]$NoStart, [switch]$Yes, [int]$Port = 9000)
# 조각보 스튜디오 설치 (Windows). 이 폴더 안에만 설치한다(.venv). 관리자 권한은 필요 없다.
#   1 Python 3.11+ 확인(없으면 winget 으로 설치할지 묻는다)  2 .venv 와 패키지
#   3 화면 파일 확인  4 Ollama(로컬 모델) 확인·설치 여부  5 바탕화면 바로 가기  6 켜기
# 모델 받기·호칭·클라우드 연결은 처음 켰을 때 뜨는 '처음 설정' 창에서 한다.
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

function Step($n, $m) { Write-Host ''; Write-Host "[$n/6] $m" -ForegroundColor Cyan }
function Ask($q) {
    if ($Yes) { return $true }
    $a = Read-Host "  $q (Y/n)"
    return ($a -eq '' -or $a -match '^[yY]')
}
function Test-Py($exe, [string[]]$pre) {
    try {
        $v = & $exe @pre -c 'import sys; print(int(sys.version_info >= (3, 11)))' 2>$null
        return ($LASTEXITCODE -eq 0 -and "$v".Trim() -eq '1')
    } catch { return $false }
}
function Find-Py {
    foreach ($c in @(@('py', '-3.12'), @('py', '-3.11'), @('python'))) {
        $exe = $c[0]; $pre = @($c | Select-Object -Skip 1)
        if (Get-Command $exe -ErrorAction SilentlyContinue) { if (Test-Py $exe $pre) { return ,([string[]](@($exe) + $pre)) } }
    }
    foreach ($p in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe")) {
        if ((Test-Path $p) -and (Test-Py $p @())) { return ,([string[]]@($p)) }
    }
    return $null
}
# winget 은 WindowsApps 폴더에 있는데, 그 폴더가 PATH 에 없는 PC 가 있다(12-08 실측: App Installer 1.29 가
# 깔려 있는데도 Get-Command 가 못 찾아 Python 설치를 권하지 못했다). 이름으로 못 찾으면 그 자리를 직접 본다.
function Find-Winget {
    $c = Get-Command winget -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    $p = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\winget.exe'
    if (Test-Path $p) { return $p }
    return $null
}
$winget = Find-Winget

Write-Host '조각보 스튜디오 설치' -ForegroundColor Cyan
Write-Host "  설치 위치: $here"

Step 1 'Python 3.11 이상'
$py = Find-Py
if (-not $py) {
    if ($winget -and (Ask 'Python 3.11 이 없습니다. winget 으로 설치할까요?')) {
        & $winget install -e --id Python.Python.3.11 --scope user --silent --accept-package-agreements --accept-source-agreements
        $py = Find-Py      # 새로 깐 Python 은 이 창의 PATH 에 아직 없다. Find-Py 가 설치 폴더를 직접 본다
    } elseif (-not $winget) {
        Write-Host '  winget(앱 설치 관리자)이 없어 자동으로 설치할 수 없습니다.' -ForegroundColor Yellow
    }
    if (-not $py) {
        Write-Host '  Python 3.11 이상을 https://www.python.org/downloads/ 에서 설치한 뒤 다시 실행해 주세요.' -ForegroundColor Yellow
        exit 1
    }
}
$pyExe = $py[0]; $pyPre = @($py | Select-Object -Skip 1)
Write-Host "  찾음: $($py -join ' ')"

Step 2 '실행 환경(.venv)과 패키지'
$venvPy = Join-Path $here '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) { & $pyExe @pyPre -m venv (Join-Path $here '.venv'); if ($LASTEXITCODE) { throw 'venv 를 만들지 못했습니다' } }
& $venvPy -m pip install --upgrade pip --quiet --disable-pip-version-check
& $venvPy -m pip install -r (Join-Path $here 'requirements.txt') --quiet --disable-pip-version-check
if ($LASTEXITCODE) { throw '패키지를 설치하지 못했습니다. 인터넷 연결을 확인해 주세요.' }
Write-Host '  설치했습니다.'

Step 3 '화면 파일'
$distIndex = Join-Path $here 'virtual-office\dist\index.html'
$getZip = '  GitHub 릴리스의 "Source code" 가 아니라 jogakbo-studio-날짜-커밋.zip(설치판)을 받으면 빌드 없이 설치됩니다.'
if (-not (Test-Path $distIndex)) {
    Write-Host '  화면 파일이 없어 직접 빌드합니다(소스 압축으로 받은 경우).'
    if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm -ErrorAction SilentlyContinue)) {
        Write-Host '  Node.js 가 없어 빌드할 수 없습니다.' -ForegroundColor Yellow
        Write-Host $getZip -ForegroundColor Yellow
        exit 1
    }
    # 화면 빌드 도구(vite 8)가 요구하는 버전. 낮으면 npm ci 뒤에야 알기 힘든 오류로 멈춘다(12-24).
    $nodeVer = [version]((& node -v) -replace '^v', '' -replace '-.*$', '')
    if ($nodeVer -lt [version]'20.19.0' -or ($nodeVer.Major -eq 21) -or ($nodeVer.Major -eq 22 -and $nodeVer.Minor -lt 12)) {
        Write-Host "  Node.js $nodeVer 로는 빌드할 수 없습니다. 20.19 이상 또는 22.12 이상이 필요합니다." -ForegroundColor Yellow
        Write-Host $getZip -ForegroundColor Yellow
        exit 1
    }
    # npm run 은 cmd.exe 로 돈다. 경로에 & 가 있으면(예: C:\Users\EH R&C) cmd 가 거기서 명령을 끊어 빌드가 깨진다(12-09).
    # 그래서 npm ci 만 npm 으로 하고, 빌드 단계는 node 로 직접 부른다(package.json 의 prebuild·build 와 같은 순서).
    Push-Location (Join-Path $here 'virtual-office')
    try {
        npm ci --no-audit --no-fund --loglevel=error
        if ($LASTEXITCODE) { throw "npm ci 실패(코드 $LASTEXITCODE)" }
        foreach ($s in @(@('scripts\bundle-furniture-manifests.mjs'), @('node_modules\typescript\bin\tsc'), @('node_modules\vite\bin\vite.js', 'build'))) {
            & node @s
            if ($LASTEXITCODE) { throw "빌드 실패: node $($s -join ' ') (코드 $LASTEXITCODE)" }
        }
    } catch {
        Write-Host "  $_" -ForegroundColor Red
        Write-Host $getZip -ForegroundColor Yellow
        exit 1
    } finally { Pop-Location }
    if (-not (Test-Path $distIndex)) {
        Write-Host '  빌드가 끝났는데 화면 파일(virtual-office\dist\index.html)이 없습니다.' -ForegroundColor Red
        Write-Host $getZip -ForegroundColor Yellow
        exit 1
    }
    Write-Host '  빌드했습니다.'
} else {
    Write-Host '  있습니다.'
}

Step 4 '로컬 모델(Ollama) - 선택'
$ollama = (Get-Command ollama -ErrorAction SilentlyContinue) -or (Test-Path "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe")
if ($ollama) {
    Write-Host '  설치돼 있습니다. 모델은 처음 설정 창에서 받습니다.'
} elseif (-not $NoOllama -and $winget -and
          (Ask 'Ollama(무료, 내 PC 에서 모델을 돌리는 프로그램)가 없습니다. 설치할까요? 없으면 API 키나 구독을 연결해 씁니다')) {
    & $winget install -e --id Ollama.Ollama --silent --accept-package-agreements --accept-source-agreements
    # winget 은 '이미 설치됨'·취소에도 0 이 아닌 코드를 낸다. 설치는 계속하고, 됐는지는 처음 설정 창이 다시 본다
    if ($LASTEXITCODE) { Write-Host "  Ollama 설치가 끝나지 않았을 수 있습니다(winget 코드 $LASTEXITCODE). 나중에 https://ollama.com 에서 설치할 수 있습니다." -ForegroundColor Yellow }
} else {
    Write-Host '  건너뜁니다. 나중에 https://ollama.com 에서 설치할 수 있습니다.'
}

Step 5 '바탕화면 바로 가기'
if (-not $NoShortcut) {
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) '조각보.lnk'))
    $lnk.TargetPath = 'powershell.exe'
    $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$here\jogakbo.ps1`" start -Port $Port"
    $lnk.WorkingDirectory = $here
    $lnk.Description = '조각보 스튜디오 켜기'
    $ico = Join-Path $here 'virtual-office\public\jogakbo.ico'      # 대상이 powershell.exe 라 지정하지 않으면 파워셸 아이콘이 뜬다
    if (Test-Path $ico) { $lnk.IconLocation = "$ico,0" }
    $lnk.Save()
    Write-Host '  바탕화면에 "조각보"를 만들었습니다.'
} else { Write-Host '  건너뜁니다.' }

Step 6 '켜기'
if ($NoStart) {
    Write-Host "  나중에 켜려면: powershell -ExecutionPolicy Bypass -File `"$here\jogakbo.ps1`" start"
} else {
    & (Join-Path $here 'jogakbo.ps1') start -Port $Port
}
Write-Host ''
Write-Host '설치를 마쳤습니다. 처음 켜면 "처음 설정" 창이 무엇이 준비됐는지 보여 줍니다.' -ForegroundColor Green
exit 0      # 마지막 외부 명령(winget 등)의 코드가 설치 결과로 새지 않게
