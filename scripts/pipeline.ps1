# Chaine batch complete. Exemples :
#   .\scripts\pipeline.ps1 -Profil test
#   .\scripts\pipeline.ps1 -Profil dev
param([ValidateSet('test', 'dev', 'scale')][string]$Profil = 'test')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

function Invoke-Job([string[]]$Arguments) {
    Write-Host "`n=== python $($Arguments -join ' ')" -ForegroundColor Cyan
    docker compose run --rm jobs python @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Echec : $($Arguments -join ' ')" }
}
docker compose up -d --wait postgres mlflow
if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL ou MLflow ne demarre pas.' }
Invoke-Job @('-m', 'data_generator.generate_history', '--profile', $Profil)
Invoke-Job @('-m', 'data_generator.seed_source')
Invoke-Job @('-m', 'spark.jobs.bronze_batch')
Invoke-Job @('-m', 'spark.jobs.quality_batch')
Invoke-Job @('-m', 'spark.jobs.silver_batch', '--already-checked')
Invoke-Job @('-m', 'spark.jobs.gold')
Invoke-Job @('-m', 'ml.train')
Invoke-Job @('-m', 'ml.predict')
Invoke-Job @('-m', 'spark.jobs.catalog')
Write-Host "`nChaine batch terminee." -ForegroundColor Green
