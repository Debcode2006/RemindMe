# Builds dist\RemindMe\RemindMe.exe, then (if Inno Setup is installed) dist\RemindMe-<version>-setup.exe
# with its SHA-256 checksum. Uses the .venv in the project root, or the python on PATH (CI).
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

function Assert-Success([string]$step) { if ($LASTEXITCODE -ne 0) { throw "$step failed" } }

Push-Location $root
try {
    New-Item -ItemType Directory -Force build | Out-Null
    & $python packaging\make_icon.py build\remindme.ico; Assert-Success "Icon"
    & $python -m PyInstaller --noconfirm --log-level WARN packaging\remindme.spec; Assert-Success "PyInstaller"

    $version = & $python -c "import remindme; print(remindme.__version__)"
    $iscc = @("${env:ProgramFiles(x86)}", "$env:ProgramFiles", "$env:LOCALAPPDATA\Programs") |
        ForEach-Object { Join-Path $_ "Inno Setup 6\ISCC.exe" } | Where-Object { Test-Path $_ } |
        Select-Object -First 1
    if (-not $iscc) { Write-Warning "Inno Setup 6 not found: installer skipped"; return }
    & $iscc /Qp "/DAppVersion=$version" installer\remindme.iss; Assert-Success "Inno Setup"

    $setup = "RemindMe-$version-setup.exe"
    $hash = (Get-FileHash "dist\$setup" -Algorithm SHA256).Hash.ToLower()
    Set-Content -Encoding ascii "dist\$setup.sha256" "$hash  $setup"
    Write-Output "Built dist\$setup"
} finally { Pop-Location }
