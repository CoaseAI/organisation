<#
U7c (Umzug WSL, Entscheidung Gruender 10.12., Frage 7): Halter der WSL-Distribution der Firma. Anleitung: README.md in diesem Ordner.

Ohne Schalter (so ruft die Aufgabe im Taskplaner es auf, bei der Anmeldung und danach je Minute):
  Laeuft schon ein Halter fuer die Distribution, geschieht nichts. Sonst startet es genau einen, ohne Fenster:
  wsl.exe -d <Distro> --exec /bin/sleep infinity
  Idempotent: Ein zweiter Aufruf findet den Halter und beendet sich; zwei gleichzeitige Aufrufe trennt ein Mutex je Distribution.
-Einrichten: legt die Aufgabe \coaseAI\Halter fuer den angemeldeten Benutzer an (eine vorhandene wird ersetzt), aus coaseai-halter.xml neben diesem
  Skript; das Skript selbst liegt danach unter %LOCALAPPDATA%\coaseAI\halter.ps1. Danach startet sie einmal.
-Entfernen: der Rueckweg. Loescht die Aufgabe, beendet den Halter und entfernt die Ablage.
Nur Gruender im eigenen Terminal (PowerShell als er selbst, ohne Administratorrechte). Kein Netz, kein Port, keine Datei in der Firma.
Weigerungen (Exit 2, vor jeder Wirkung): distro_ungueltig, schalter_widerspruch. Sie gehen ueber [Console]::Error, nicht ueber das Cmdlet
fuer Fehlermeldungen: Mit $ErrorActionPreference = 'Stop' wuerde es abbrechen, und powershell.exe -File endete mit Exit 1 statt 2.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Distro,
    [switch]$Einrichten,
    [switch]$Entfernen
)
Set-StrictMode -Version 3
$ErrorActionPreference = 'Stop'

$AufgabePfad = '\coaseAI\'
$AufgabeName = 'Halter'
$Ablage = Join-Path $env:LOCALAPPDATA 'coaseAI'
$Wsl = Join-Path $env:SystemRoot 'System32\wsl.exe'
$HalterArgumente = @('-d', $Distro, '--exec', '/bin/sleep', 'infinity')

if ($Distro -notmatch '^[A-Za-z0-9._-]{1,64}$') {
    [Console]::Error.WriteLine('distro_ungueltig: nur Buchstaben, Ziffern, Punkt, Unterstrich und Bindestrich, hoechstens 64 Zeichen')
    exit 2
}
if ($Einrichten -and $Entfernen) {
    [Console]::Error.WriteLine('schalter_widerspruch: entweder -Einrichten oder -Entfernen')
    exit 2
}

function Get-Halter {
    # Die laufenden Halter dieser Distribution: wsl.exe mit genau dieser Befehlszeile.
    $muster = '(^|\s)-d\s+"?' + [regex]::Escape($Distro) + '"?\s+--exec\s+/bin/sleep\s+infinity\s*$'
    @(Get-CimInstance -ClassName Win32_Process -Filter "Name = 'wsl.exe'" | Where-Object { $_.CommandLine -and $_.CommandLine -match $muster })
}

if ($Entfernen) {
    Unregister-ScheduledTask -TaskPath $AufgabePfad -TaskName $AufgabeName -Confirm:$false -ErrorAction SilentlyContinue
    foreach ($prozess in Get-Halter) {
        Invoke-CimMethod -InputObject $prozess -MethodName Terminate | Out-Null
    }
    Remove-Item -LiteralPath (Join-Path $Ablage 'halter.ps1') -ErrorAction SilentlyContinue
    Write-Output 'entfernt: Aufgabe \coaseAI\Halter geloescht, Halter beendet'
    exit 0
}

if ($Einrichten) {
    $vorlage = Join-Path $PSScriptRoot 'coaseai-halter.xml'
    $skript = Join-Path $Ablage 'halter.ps1'
    New-Item -ItemType Directory -Force -Path $Ablage | Out-Null
    if ($PSCommandPath -ne $skript) {
        Copy-Item -LiteralPath $PSCommandPath -Destination $skript -Force
    }
    $benutzer = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $xml = Get-Content -LiteralPath $vorlage -Raw -Encoding UTF8
    $xml = $xml.Replace('{{BENUTZER}}', [System.Security.SecurityElement]::Escape($benutzer))
    $xml = $xml.Replace('{{SKRIPT}}', [System.Security.SecurityElement]::Escape($skript))
    $xml = $xml.Replace('{{DISTRO}}', $Distro)
    # Anmeldetyp Password: Das Kennwort wird nur hier abgefragt, nur an Register-ScheduledTask uebergeben und nirgends gespeichert.
    $kennwort = Read-Host -Prompt "Windows-Kennwort fuer $benutzer" -AsSecureString
    $zeiger = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($kennwort)
    try {
        $klartext = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($zeiger)
        Register-ScheduledTask -TaskPath $AufgabePfad -TaskName $AufgabeName -Xml $xml -User $benutzer -Password $klartext -Force | Out-Null
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($zeiger)
        $klartext = $null
    }
    Start-ScheduledTask -TaskPath $AufgabePfad -TaskName $AufgabeName
    Write-Output "eingerichtet: Aufgabe \coaseAI\Halter fuer $benutzer, Distribution $Distro"
    exit 0
}

# Halter: hoechstens einer je Distribution.
$mutex = New-Object System.Threading.Mutex($false, "Local\coaseai-halter-$Distro")
try {
    $frei = $mutex.WaitOne(0)
} catch [System.Threading.AbandonedMutexException] {
    $frei = $true
}
if (-not $frei) {
    exit 0  # ein zweiter Aufruf laeuft gerade
}
try {
    if (@(Get-Halter).Count -eq 0) {
        Start-Process -FilePath $Wsl -ArgumentList $HalterArgumente -WindowStyle Hidden | Out-Null
    }
} finally {
    $mutex.ReleaseMutex()
    $mutex.Dispose()
}
exit 0
