# Arrete les conteneurs du projet. Les volumes, donc les donnees, sont conserves.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
docker compose --profile stream --profile orchestration --profile ui --profile jobs stop
