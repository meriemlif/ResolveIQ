# Demarre la plateforme par etages, pour ne pas saturer la memoire au demarrage.
#   .\scripts\start.ps1                 tout
#   .\scripts\start.ps1 -SansAirflow    sans l'orchestrateur (economise environ 1 Go)
param([switch]$SansAirflow)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

function Start-Stage([string[]]$Services) {
    Write-Host "`n=== $($Services -join ', ')" -ForegroundColor Cyan
    docker compose --profile stream --profile orchestration --profile ui up -d --wait --wait-timeout 240 @Services
    if ($LASTEXITCODE -ne 0) { throw "Demarrage impossible : $($Services -join ', ')" }
}
Start-Stage @('postgres', 'mlflow')
Start-Stage @('kafka', 'connect')
docker compose run --rm jobs python -m ingestion.register_connector
if ($LASTEXITCODE -ne 0) { throw 'Connecteur Debezium non operationnel.' }
Start-Stage @('streaming')
Start-Stage @('dashboard', 'grafana')
if (-not $SansAirflow) { Start-Stage @('airflow') }
Write-Host @"

Dashboard metier : http://127.0.0.1:18501
Grafana          : http://127.0.0.1:13000   (admin / GRAFANA_ADMIN_PASSWORD dans .env)
Airflow          : http://127.0.0.1:18080   (admin / AIRFLOW_ADMIN_PASSWORD dans .env)
MLflow           : http://127.0.0.1:15000
"@
