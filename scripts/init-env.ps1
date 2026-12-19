# Crée .env avec des secrets aléatoires propres à cette machine. N'écrase jamais un .env existant.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$target = Join-Path $root '.env'
if (Test-Path $target) { Write-Host '.env existe deja : rien a faire.'; exit 0 }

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
[System.IO.File]::WriteAllLines($target, [string[]]$lines)
Write-Host '.env cree avec des secrets aleatoires (fichier ignore par Git).'
