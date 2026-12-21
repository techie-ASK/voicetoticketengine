$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    .venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    npm.cmd --prefix frontend ci --no-audit
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
