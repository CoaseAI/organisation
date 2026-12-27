<#
ABH2 (S-861): Array-Form unter Set-StrictMode -Version 3 in Windows PowerShell 5.1. Prueft die Auswahl der zu loeschenden Staende aus abholen.ps1
mit 0, 1 und mehreren Treffern; .Count darf nie werfen. Aufruf: powershell -File abholen-test.ps1 (Exit 0 = grün, Ausgabe abh2_ok).
#>
Set-StrictMode -Version 3
$ErrorActionPreference = 'Stop'
$fehler = 0

function Wegwahl($alle, [int]$n) {
    # Dieselbe Form wie in abholen.ps1.
    $weg = @()
    if ($alle.Count -gt $n) { $weg = @($alle | Select-Object -First ($alle.Count - $n)) }
    return , $weg
}

foreach ($fall in @(@{ anzahl = 7; n = 7; erwartet = 0 }, @{ anzahl = 8; n = 7; erwartet = 1 }, @{ anzahl = 10; n = 7; erwartet = 3 }, @{ anzahl = 0; n = 7; erwartet = 0 })) {
    $alle = @(1..$fall.anzahl | Where-Object { $_ -gt 0 } | ForEach-Object { "firma-$_" })
    $weg = Wegwahl $alle $fall.n
    if ($weg.Count -ne $fall.erwartet) { Write-Output ("abh2_fehler: anzahl={0} erwartet={1} ist={2}" -f $fall.anzahl, $fall.erwartet, $weg.Count); $fehler++ }
}

# Das Skript selbst: keine Zuweisung aus einem if-Ausdruck, und der Parser akzeptiert es.
$skript = Join-Path (Split-Path $PSScriptRoot -Parent) 'abholen.ps1'
$text = Get-Content -LiteralPath $skript -Raw -Encoding UTF8
if ($text -match '\$weg\s*=\s*if\b') { Write-Output 'abh2_fehler: $weg aus if-Ausdruck'; $fehler++ }
$fehlerListe = $null
[void][System.Management.Automation.Language.Parser]::ParseInput($text, [ref]$null, [ref]$fehlerListe)
if ($fehlerListe.Count -gt 0) { Write-Output 'abh2_fehler: Syntax'; $fehler++ }

if ($fehler -gt 0) { exit 1 }
Write-Output 'abh2_ok'
exit 0
