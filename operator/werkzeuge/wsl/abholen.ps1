<#
S-818 (F-227): Abholung der taeglichen Sicherung der Firma aus WSL auf ein Windows-Laufwerk. Anleitung: README.md in diesem Ordner.

Ohne Schalter (so ruft die Aufgabe im Taskplaner es auf, taeglich):
  Liest die Archive firma-<ts>.tar.gz samt .sha256 aus \\wsl$\<Distro>\<FirmaPfad>\sicherung\ (nur lesen, automount in WSL bleibt aus), kopiert neue
  Staende in den Zielordner, prueft sha256 der Kopie gegen die Datei .sha256 und gegen die Quelle, und behaelt die neuesten N Staende (N aus
  laufzeit\konfiguration.json der Firma, Schluessel sicherung_staende, Standard 7, 1 bis 365). Geloescht wird nur, was das Namensmuster trifft und
  nur nach erfolgreicher Pruefung des neuen Stands. Eine Zeile je Lauf nach <Ziel>\abholen.log.
-Probe: entpackt den neuesten Stand in einen neuen, leeren Probeordner unter <Ziel>\probe-<ts> (tar.exe) und prueft jede Datei gegen manifest.json.
-Einrichten: legt die Aufgabe \coaseAI\Abholen fuer den angemeldeten Benutzer an, aus coaseai-abholen.xml neben diesem Skript; das Skript liegt danach
  unter %LOCALAPPDATA%\coaseAI\abholen.ps1.
-Entfernen: der Rueckweg. Loescht die Aufgabe und die Ablage des Skripts, nie die abgeholten Staende.
Nur Gruender im eigenen Terminal (PowerShell als er selbst, ohne Administratorrechte). Kein Netz, kein Port. Weigerungen (Exit 2, vor jeder Wirkung):
distro_ungueltig, firma_pfad_ungueltig, ziel_ungueltig, schalter_widerspruch, staende_ungueltig. Pruefung fehlgeschlagen: Exit 3, nichts wird geloescht.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Distro,
    [Parameter(Mandatory = $true)][string]$FirmaPfad,
    [Parameter(Mandatory = $true)][string]$Ziel,
    [switch]$Probe,
    [switch]$Einrichten,
    [switch]$Entfernen
)
Set-StrictMode -Version 3
$ErrorActionPreference = 'Stop'

$AufgabePfad = '\coaseAI\'
$AufgabeName = 'Abholen'
$Ablage = Join-Path $env:LOCALAPPDATA 'coaseAI'
$Muster = '^firma-[0-9]{8}T[0-9]{6}Z\.tar\.gz$'

function Weigern([string]$text) { [Console]::Error.WriteLine($text); exit 2 }

if ($Distro -notmatch '^[A-Za-z0-9._-]{1,64}$') { Weigern 'distro_ungueltig: nur Buchstaben, Ziffern, Punkt, Unterstrich und Bindestrich, hoechstens 64 Zeichen' }
if ($FirmaPfad -notmatch '^/[A-Za-z0-9._/-]{1,200}$' -or $FirmaPfad -match '\.\.') { Weigern 'firma_pfad_ungueltig: absoluter Pfad in der Distribution, nur Buchstaben, Ziffern, Punkt, Unterstrich, Bindestrich und Schraegstrich' }
# Das Ziel liegt auf einem lokalen Windows-Laufwerk (Laufwerksbuchstabe), nie auf \\wsl$ oder einer Netzfreigabe.
if ($Ziel -notmatch '^[A-Za-z]:\\[^<>:"|?*]{1,200}$' -or $Ziel -match '\.\.' -or $Ziel -match '(?i)wsl') { Weigern 'ziel_ungueltig: lokaler Windows-Pfad mit Laufwerksbuchstaben, ohne .. und ohne wsl' }
if (@($Probe, $Einrichten, $Entfernen).Where({ $_ }).Count -gt 1) { Weigern 'schalter_widerspruch: hoechstens einer von -Probe, -Einrichten, -Entfernen' }

if ($Entfernen) {
    Unregister-ScheduledTask -TaskPath $AufgabePfad -TaskName $AufgabeName -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath (Join-Path $Ablage 'abholen.ps1') -ErrorAction SilentlyContinue
    Write-Output 'entfernt: Aufgabe \coaseAI\Abholen geloescht, abgeholte Staende bleiben'
    exit 0
}

if ($Einrichten) {
    $vorlage = Join-Path $PSScriptRoot 'coaseai-abholen.xml'
    $skript = Join-Path $Ablage 'abholen.ps1'
    New-Item -ItemType Directory -Force -Path $Ablage | Out-Null
    if ($PSCommandPath -ne $skript) { Copy-Item -LiteralPath $PSCommandPath -Destination $skript -Force }
    $benutzer = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $xml = Get-Content -LiteralPath $vorlage -Raw -Encoding UTF8
    $xml = $xml.Replace('{{BENUTZER}}', [System.Security.SecurityElement]::Escape($benutzer))
    $xml = $xml.Replace('{{SKRIPT}}', [System.Security.SecurityElement]::Escape($skript))
    $xml = $xml.Replace('{{DISTRO}}', $Distro)
    $xml = $xml.Replace('{{FIRMA}}', [System.Security.SecurityElement]::Escape($FirmaPfad))
    $xml = $xml.Replace('{{ZIEL}}', [System.Security.SecurityElement]::Escape($Ziel))
    Register-ScheduledTask -TaskPath $AufgabePfad -TaskName $AufgabeName -Xml $xml -Force | Out-Null
    Write-Output "eingerichtet: Aufgabe \coaseAI\Abholen fuer $benutzer, Distribution $Distro, Ziel $Ziel"
    exit 0
}

$Quelle = '\\wsl$\' + $Distro + ($FirmaPfad -replace '/', '\') + '\sicherung'
New-Item -ItemType Directory -Force -Path $Ziel | Out-Null
$Log = Join-Path $Ziel 'abholen.log'
function Protokoll([string]$ereignis, [string]$felder = '') {
    Add-Content -LiteralPath $Log -Encoding UTF8 -Value ("{0} {1} {2}" -f (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'), $ereignis, $felder)
}

function Get-Staende([string]$ordner) {
    # Namen, die das Muster treffen, aelteste zuerst; alles andere zaehlt nicht und bleibt unberuehrt.
    @(Get-ChildItem -LiteralPath $ordner -File -ErrorAction Stop | Where-Object { $_.Name -match $Muster } | Sort-Object Name)
}

function Get-Soll([string]$sidecar, [string]$name) {
    $zeile = (Get-Content -LiteralPath $sidecar -Encoding UTF8 -TotalCount 1)
    if ($zeile -notmatch ('^([0-9a-f]{64})  ' + [regex]::Escape($name) + '$')) { return $null }
    return $Matches[1]
}

if ($Probe) {
    $neuester = @(Get-Staende $Ziel | Select-Object -Last 1)
    if ($neuester.Count -eq 0) { Protokoll 'probe_fehlgeschlagen' 'grund=kein_stand'; exit 3 }
    $probeOrdner = Join-Path $Ziel ('probe-' + (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ'))
    # Fehlerwege der Probe (S-874): jeder schreibt den Grund ins Log und beendet das Skript mit Code 3.
    if (Test-Path -LiteralPath $probeOrdner) { Protokoll 'probe_fehlgeschlagen' 'grund=probeordner_besteht'; exit 3 }   # neu und leer, nie wiederverwendet
    $tar = Join-Path $env:SystemRoot 'System32\tar.exe'
    if (-not (Test-Path -LiteralPath $tar -PathType Leaf)) { Protokoll 'probe_fehlgeschlagen' 'grund=tar_fehlt'; exit 3 }
    New-Item -ItemType Directory -Path $probeOrdner | Out-Null
    & $tar -xzf $neuester[0].FullName -C $probeOrdner
    if ($LASTEXITCODE -ne 0) { Protokoll 'probe_fehlgeschlagen' 'grund=entpacken'; exit 3 }
    $manifestDatei = Join-Path $probeOrdner 'manifest.json'
    if (-not (Test-Path -LiteralPath $manifestDatei -PathType Leaf)) { Protokoll 'probe_fehlgeschlagen' 'grund=manifest_fehlt'; exit 3 }
    try { $manifest = Get-Content -LiteralPath $manifestDatei -Raw -Encoding UTF8 | ConvertFrom-Json } catch {
        Protokoll 'probe_fehlgeschlagen' 'grund=manifest_ungueltig'; exit 3
    }
    if ($null -eq $manifest -or $null -eq $manifest.PSObject.Properties['pruefsummen']) { Protokoll 'probe_fehlgeschlagen' 'grund=manifest_ungueltig'; exit 3 }
    $zahl = 0
    foreach ($eintrag in $manifest.pruefsummen.PSObject.Properties) {
        $datei = Join-Path $probeOrdner ($eintrag.Name -replace '/', '\')
        if (-not (Test-Path -LiteralPath $datei -PathType Leaf) -or (Get-FileHash -LiteralPath $datei -Algorithm SHA256).Hash.ToLower() -ne $eintrag.Value) {
            Protokoll 'probe_fehlgeschlagen' ('datei=' + $eintrag.Name); exit 3
        }
        $zahl++
    }
    Protokoll 'probe_ok' ("archiv={0} dateien={1}" -f $neuester[0].Name, $zahl)
    Write-Output "probe_ok: $zahl Dateien in $probeOrdner"
    exit 0
}

try {
# N aus der Konfiguration der Firma (nur lesen); das Lesen steht im try (S-861, k2).
$n = 7
$konfig = Join-Path (Split-Path $Quelle -Parent) 'laufzeit\konfiguration.json'
if (Test-Path -LiteralPath $konfig -PathType Leaf) {
    $wert = (Get-Content -LiteralPath $konfig -Raw -Encoding UTF8 | ConvertFrom-Json).PSObject.Properties['sicherung_staende']
    if ($wert) {
        if ($wert.Value -isnot [int] -and $wert.Value -isnot [long]) { Protokoll 'abholen_fehlgeschlagen' 'grund=staende_ungueltig'; exit 2 }
        $n = [int]$wert.Value
    }
}
if ($n -lt 1 -or $n -gt 365) { Protokoll 'abholen_fehlgeschlagen' 'grund=staende_ungueltig'; exit 2 }

$neu = 0
foreach ($stand in Get-Staende $Quelle) {
    # PowerShell ist nicht case-sensitiv: eine Variable ziel waere der Parameter Ziel (S-861). Darum StandZiel.
    $standZiel = Join-Path $Ziel $stand.Name
    if (Test-Path -LiteralPath $standZiel) { continue }
    $sidecar = $stand.FullName + '.sha256'
    if (-not (Test-Path -LiteralPath $sidecar -PathType Leaf)) { continue }   # noch nicht fertig geschrieben
    $soll = Get-Soll $sidecar $stand.Name
    if (-not $soll) { Protokoll 'abholen_fehlgeschlagen' ('archiv=' + $stand.Name + ' grund=sidecar_ungueltig'); exit 3 }
    $temp = $standZiel + '.tmp'
    Copy-Item -LiteralPath $stand.FullName -Destination $temp -Force
    $ist = (Get-FileHash -LiteralPath $temp -Algorithm SHA256).Hash.ToLower()
    if ($ist -ne $soll) {
        Remove-Item -LiteralPath $temp -Force
        Protokoll 'abholen_fehlgeschlagen' ('archiv=' + $stand.Name + ' grund=sha256_abweichend')
        exit 3   # nichts loeschen
    }
    Move-Item -LiteralPath $temp -Destination $standZiel
    Set-Content -LiteralPath ($standZiel + '.sha256') -Value ("$soll  " + $stand.Name) -Encoding UTF8
    $neu++
}

$alle = @(Get-Staende $Ziel)
# Immer ein Array: ein if-Ausdruck entpackt 0 Treffer zu $null und 1 Treffer zum Einzelobjekt, und StrictMode 3 wirft dann bei .Count (S-861).
$weg = @()
if ($alle.Count -gt $n) { $weg = @($alle | Select-Object -First ($alle.Count - $n)) }
foreach ($alt in $weg) {
    Remove-Item -LiteralPath $alt.FullName -Force
    Remove-Item -LiteralPath ($alt.FullName + '.sha256') -Force -ErrorAction SilentlyContinue
}
$bleiben = @(Get-Staende $Ziel).Count
Protokoll 'abholen_ok' ("neu={0} staende={1} n={2} geloescht={3}" -f $neu, $bleiben, $n, $weg.Count)
} catch {
    # Jeder unerwartete Abbruch hinterlaesst eine Zeile mit Grund im Log (S-861); nichts wird danach geloescht.
    Protokoll 'abholen_fehlgeschlagen' ('grund=' + (($_.Exception.Message -replace '[\r\n]+', ' ')))
    exit 3
}
exit 0
