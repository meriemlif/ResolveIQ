# Lance tous les tests. La plateforme doit etre demarree pour les tests de l'API.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
docker compose run --rm jobs python -m pytest -q -p no:cacheprovider tests --ignore tests/test_api.py
if ($LASTEXITCODE -ne 0) { throw 'Echec des tests de la chaine de donnees.' }
$secret = (Get-Content .env | Where-Object { $_ -like 'RESOLVEIQ_DB_PASSWORD=*' }) -replace '^[^=]+=', ''
$env:RESOLVEIQ_DB_PASSWORD = $secret
docker compose run --rm -e RESOLVEIQ_DB_PASSWORD -e RESOLVEIQ_URL=http://resolveiq:8000 jobs `
    python -m pytest -q -p no:cacheprovider tests/test_api.py
if ($LASTEXITCODE -ne 0) { throw 'Echec des tests de l''API.' }
Push-Location frontend
try {
    npm test
    if ($LASTEXITCODE -ne 0) { throw 'Echec des tests de l''interface.' }
} finally { Pop-Location }
