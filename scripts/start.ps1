# Demarre la plateforme par etages, pour ne pas saturer la memoire au demarrage.
#   .\scripts\start.ps1                 tout, avec l'activite de fond
#   .\scripts\start.ps1 -SansAirflow    sans l'orchestrateur (economise environ 1 Go)
#   .\scripts\start.ps1 -SansActivite   la source ne recoit que les rafales de simulate.ps1
#   .\scripts\start.ps1 -Consultation   ResolveIQ seul, sur les dernieres donnees publiees
param([switch]$SansAirflow, [switch]$SansActivite, [switch]$Consultation)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

function Start-Stage([string[]]$Services) {
    Write-Host "`n=== $($Services -join ', ')" -ForegroundColor Cyan
    docker compose --profile stream --profile orchestration --profile ui up -d --wait --wait-timeout 240 @Services
    if ($LASTEXITCODE -ne 0) { throw "Demarrage impossible : $($Services -join ', ')" }
}
& "$PSScriptRoot\init-env.ps1"
Start-Stage @('postgres')
docker compose exec -T postgres bash /docker-entrypoint-initdb.d/03_resolveiq.sh
if ($LASTEXITCODE -ne 0) { throw 'Role ResolveIQ non cree.' }
Start-Stage @('resolveiq')
if (-not $Consultation) {
    Start-Stage @('mlflow')
    Start-Stage @('kafka', 'connect')
    docker compose run --rm jobs python -m ingestion.register_connector
    if ($LASTEXITCODE -ne 0) { throw 'Connecteur Debezium non operationnel.' }
    Start-Stage @('streaming')
    if (-not $SansActivite) { Start-Stage @('activity') }
    Start-Stage @('grafana', 'dashboard')
    if (-not $SansAirflow) { Start-Stage @('airflow') }
}
Write-Host @"

ResolveIQ            : http://127.0.0.1:18600   (responsable, analyste ou admin ;
                       mots de passe RESOLVEIQ_..._PASSWORD dans .env)
Grafana              : http://127.0.0.1:13000   (admin / GRAFANA_ADMIN_PASSWORD dans .env)
Airflow              : http://127.0.0.1:18080   (admin / AIRFLOW_ADMIN_PASSWORD dans .env)
MLflow               : http://127.0.0.1:15000
Streamlit (secours)  : http://127.0.0.1:18501
"@
