param(
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "CINEMA MASTERY AI setup" -ForegroundColor Cyan

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "uv is required. Install it from https://docs.astral.sh/uv/getting-started/installation/"
}

uv python install 3.12
uv venv --python 3.12 .venv

if (-not $SkipInstall) {
    uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
}

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}

New-Item -ItemType Directory -Force data/sqlite, data/chroma, data/documents, exports, logs | Out-Null
Write-Host ""
Write-Host "Setup complete." -ForegroundColor Green
Write-Host "Run:" -ForegroundColor Cyan
Write-Host ".\.venv\Scripts\Activate.ps1"
Write-Host "streamlit run app/main.py"
