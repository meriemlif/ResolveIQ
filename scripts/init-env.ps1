# Crée .env avec des secrets aléatoires propres à cette machine. Sur un .env existant, ajoute
# seulement les variables manquantes : aucune valeur n'est jamais modifiée.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$target = Join-Path $root '.env'
$existing = if (Test-Path $target) { @(Get-Content $target -Encoding UTF8) } else { $null }

$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
function New-Secret([int]$bytes) {
    $buffer = New-Object byte[] $bytes
    $rng.GetBytes($buffer)
    return -join ($buffer | ForEach-Object { $_.ToString('x2') })
}
$lines = Get-Content (Join-Path $root '.env.example') -Encoding UTF8 | ForEach-Object {
    if ($_ -match '^([A-Z_]+)=__FERNET__$') {
        $key = New-Object byte[] 32
        $rng.GetBytes($key)
        "$($Matches[1])=" + [Convert]::ToBase64String($key).Replace('+', '-').Replace('/', '_')
    } elseif ($_ -match '^([A-Z_]+)=__SECRET__$') {
        "$($Matches[1])=$(New-Secret 16)"
    } else { $_ }
}
if ($null -ne $existing) {
    $known = $existing | ForEach-Object { if ($_ -match '^([A-Z_]+)=') { $Matches[1] } }
    $missing = @($lines | Where-Object { $_ -match '^([A-Z_]+)=' -and $known -notcontains $Matches[1] })
    if (-not $missing) { Write-Host '.env est deja complet : rien a faire.'; exit 0 }
    [System.IO.File]::WriteAllLines($target, [string[]]($existing + $missing))
    Write-Host ".env complete : $($missing.Count) variable(s) ajoutee(s), aucune modifiee."
    exit 0
}
[System.IO.File]::WriteAllLines($target, [string[]]$lines)
Write-Host '.env cree avec des secrets aleatoires (fichier ignore par Git).'
