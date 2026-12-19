# Simule l'activite du support pendant la demonstration.
param([int]$Duree = 120, [double]$Debit = 3)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$rate = $Debit.ToString([System.Globalization.CultureInfo]::InvariantCulture)
docker compose run --rm jobs python -m data_generator.simulate_stream --duration $Duree --rate $rate
