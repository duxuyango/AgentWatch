param(
    [string]$Version = "1.2.0",
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not $Python) {
    if (Test-Path "$Root\.venv\Scripts\python.exe") {
        $Python = "$Root\.venv\Scripts\python.exe"
    } else {
        $Python = "python"
    }
}

Write-Host "[1/4] Ensuring PyInstaller and brand .ico icon..."
& $Python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    & $Python -m pip install --upgrade pyinstaller
}
& $Python -c "from agentwatch.actions.windows_shortcuts import get_ico_path; from pathlib import Path; import shutil; p=get_ico_path(); d=Path('assets/agentwatch.ico'); d.parent.mkdir(parents=True, exist_ok=True); p.resolve()!=d.resolve() and shutil.copy2(p, d); print('ICO ready:', d)"

Write-Host "[2/4] Building standalone onedir bundle via PyInstaller..."
if (Test-Path "$Root\dist\AgentWatch") { Remove-Item "$Root\dist\AgentWatch" -Recurse -Force }
& $Python -m PyInstaller --noconfirm --clean "$Root\packaging\agentwatch.spec"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[3/4] Running live smoke test on built AgentWatch.exe..."
$env:AGENTWATCH_HOME = Join-Path $env:TEMP ("aw_smoke_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $env:AGENTWATCH_HOME -Force | Out-Null
$proc = Start-Process -FilePath "$Root\dist\AgentWatch\AgentWatch.exe" -ArgumentList "--web-only" -PassThru -WindowStyle Hidden
try {
    $ok = $false
    for ($i = 0; $i -lt 80; $i++) {
        Start-Sleep -Milliseconds 300
        try {
            $r1 = Invoke-WebRequest -Uri "http://127.0.0.1:18765/api/v1/hud" -UseBasicParsing -TimeoutSec 2
            $r2 = Invoke-WebRequest -Uri "http://127.0.0.1:18765/css/dashboard.css" -UseBasicParsing -TimeoutSec 2
            $r3 = Invoke-WebRequest -Uri "http://127.0.0.1:18765/js/projects.js" -UseBasicParsing -TimeoutSec 2
            if ($r1.StatusCode -eq 200 -and $r2.StatusCode -eq 200 -and $r3.StatusCode -eq 200) {
                $ok = $true
                break
            }
        } catch {}
    }
    if (-not $ok) { throw "Smoke test failed: AgentWatch.exe did not respond with HTTP 200" }
    Write-Host "  [OK] Standalone AgentWatch.exe booted and served API + modular CSS/JS!"
} finally {
    if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
    Remove-Item $env:AGENTWATCH_HOME -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "[4/4] Creating Portable ZIP & optional Setup.exe..."
$OutDir = "$Root\dist\installers"
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
$PortableZip = "$OutDir\AgentWatch-v$Version-Portable-win64.zip"
if (Test-Path $PortableZip) { Remove-Item $PortableZip -Force }
Compress-Archive -Path "$Root\dist\AgentWatch" -DestinationPath $PortableZip -CompressionLevel Optimal
Write-Host "  [OK] Created $PortableZip"

$Iscc = (Get-Command iscc -ErrorAction SilentlyContinue)
if (-not $Iscc) {
    foreach ($cand in @("C:\Program Files (x86)\Inno Setup 6\ISCC.exe", "C:\Program Files\Inno Setup 6\ISCC.exe")) {
        if (Test-Path $cand) { $Iscc = $cand; break }
    }
}
if ($Iscc) {
    & $Iscc "/DMyAppVersion=$Version" "$Root\packaging\installer.iss"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "  [OK] Created $OutDir\AgentWatch-v$Version-Setup.exe"
} else {
    Write-Host "  [INFO] Inno Setup (iscc) not installed locally; Portable ZIP ready (GitHub Actions release.yml builds Setup.exe automatically)."
}
