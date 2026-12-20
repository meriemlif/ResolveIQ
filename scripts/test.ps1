# Lance tous les tests. La plateforme doit etre demarree pour les tests de l'API.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
docker compose run --rm jobs python -m pytest -q -p no:cacheprovider tests --ignore tests/test_api.py
if ($LASTEXITCODE -ne 0) { throw 'Echec des tests de la chaine de donnees.' }
# Les secrets passent par l'environnement, jamais sur la ligne de commande.
$names = 'RESOLVEIQ_DB_PASSWORD', 'RESOLVEIQ_APP_PASSWORD', 'RESOLVEIQ_RESPONSABLE_PASSWORD',
    'RESOLVEIQ_ANALYSTE_PASSWORD', 'RESOLVEIQ_ADMIN_PASSWORD'
$lines = Get-Content .env
$options = foreach ($name in $names) {
    $line = $lines | Where-Object { $_ -like "$name=*" } | Select-Object -First 1
    Set-Item "env:$name" ($line -replace '^[^=]+=', '')
    '-e'; $name
}
try {
    docker compose run --rm @options -e RESOLVEIQ_URL=http://resolveiq:8000 jobs `
        python -m pytest -q -p no:cacheprovider tests/test_api.py
    if ($LASTEXITCODE -ne 0) { throw 'Echec des tests de l''API.' }
} finally { $names | ForEach-Object { Remove-Item "env:$_" -ErrorAction SilentlyContinue } }
Push-Location frontend
try {
    npm test
    if ($LASTEXITCODE -ne 0) { throw 'Echec des tests de l''interface.' }
} finally { Pop-Location }
