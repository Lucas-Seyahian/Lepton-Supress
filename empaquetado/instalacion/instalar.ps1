<#
  Instala (o actualiza) Lepton Supress para el usuario actual, SIN permisos de administrador.

  - Copia la carpeta "programa" a %LOCALAPPDATA%\Programs\LeptonSupress
  - Crea accesos directos en el Escritorio y en el menú Inicio (carpeta "Lepton Supress")
  - Activa el inicio automático con Windows (la app lo registra en HKCU\...\CurrentVersion\Run con
    "LeptonSupress.exe -m lepton_supress --inicio-automatico si"; arranca con --bandeja).
    Solo la PRIMERA vez: deja la marca <instalación>\inicio_automatico.txt y, al actualizar, si
    la marca está, respeta lo que el usuario haya elegido en Ajustes (no lo toca).
    Informa el resultado en una línea "INICIO_AUTOMATICO=activado|respetado:si|respetado:no|error:<motivo>"
    (la lee el instalador .exe).
  - Versión: la nueva está en <programa>\version.txt (lo escribe armar.py) y queda en la carpeta
    instalada. Informa "VERSION=<nueva>" y, al actualizar, "VERSION_ANTERIOR=<la que había>" (solo si
    había un version.txt válido); el instalador .exe las usa en la pantalla final.
  - Al actualizar conserva (no los borra el /MIR): inicio_automatico.txt, nombre_original_microfono.txt
    y registro_admin.txt (los dos últimos los escribe admin\LeptonSupressAdmin.exe).

  Parámetros (para pruebas):
    -Destino, -CarpetaEscritorio, -CarpetaMenu   rutas alternativas
    -SinPreguntas      no muestra ventanas; no abre la app al final
    -CerrarSinPreguntar con -SinPreguntas: si la app está abierta, la cierra
#>
param(
    [string]$Destino,
    [string]$CarpetaEscritorio,
    [string]$CarpetaMenu,
    [switch]$SinPreguntas,
    [switch]$CerrarSinPreguntar
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'comun.ps1')
$script:SinPreguntas = [bool]$SinPreguntas
$script:CerrarSinPreguntar = [bool]$CerrarSinPreguntar

if (-not $Destino) { $Destino = Get-DestinoPorDefecto }
if (-not $CarpetaEscritorio) { $CarpetaEscritorio = Get-EscritorioPorDefecto }
if (-not $CarpetaMenu) { $CarpetaMenu = Get-MenuPorDefecto }
$Destino = [IO.Path]::GetFullPath($Destino).TrimEnd('\')
$Origen = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..')).TrimEnd('\')

Write-Host ''
Write-Host '=== Instalación de Lepton Supress ==='
Write-Host "Desde: $Origen"
Write-Host "Hacia: $Destino"
Write-Host ''

try {
    if (-not [Environment]::Is64BitOperatingSystem) {
        throw 'Lepton Supress necesita Windows de 64 bits.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Origen 'python\LeptonSupress.exe')) -or
        -not (Test-Path -LiteralPath (Join-Path $Origen 'app\lepton_supress\__main__.py'))) {
        throw "La carpeta del instalador está incompleta (falta '$Origen\python' o '$Origen\app'). Volvé a copiar la carpeta completa."
    }
    if ($Origen -ieq $Destino) {
        throw 'Este instalador ya está dentro de la carpeta instalada. Usá el de la carpeta que te pasaron.'
    }
    $yaEstaba = Test-Path -LiteralPath $Destino
    if ($yaEstaba -and -not (Test-CarpetaPrograma $Destino) -and
        @(Get-ChildItem -LiteralPath $Destino -Force).Count -gt 0) {
        throw "La carpeta '$Destino' ya existe y no es de Lepton Supress. No se toca."
    }

    if ($yaEstaba) {
        Write-Host 'Ya estaba instalada: se va a actualizar.'
        # El pedido de cierre lo hace la versión NUEVA (la instalada podría no conocer --salir).
        if (-not (Close-LeptonSupress $Destino 'actualizarla' (Join-Path $Origen 'python\LeptonSupress.exe'))) {
            Show-Aviso 'No se actualizó Lepton Supress porque sigue abierta. Cerrala y volvé a hacer doble clic en "Instalar Lepton Supress".' 'Warning'
            exit 2
        }
    }

    # Versión nueva y la que estaba instalada (se lee ANTES de copiar, porque la copia la reemplaza).
    $version = Get-VersionDe $Origen
    $versionAnterior = if ($yaEstaba) { Get-VersionDe $Destino } else { '' }
    if ($version) { Write-Host "VERSION=$version" }
    if ($versionAnterior) { Write-Host "VERSION_ANTERIOR=$versionAnterior" }

    Write-Host 'Copiando archivos (puede tardar un minuto)...'
    New-Item -ItemType Directory -Force -Path $Destino | Out-Null
    # /MIR deja la carpeta igual a la nueva versión (borra lo que sobró de la anterior).
    $rc = Start-Process -FilePath "$env:SystemRoot\System32\robocopy.exe" -Wait -PassThru -NoNewWindow -ArgumentList @(
        "`"$Origen`"", "`"$Destino`"", '/MIR', '/R:2', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP',
        '/XF', 'inicio_automatico.txt', 'nombre_original_microfono.txt', 'registro_admin.txt')
    if ($rc.ExitCode -ge 8) { throw "No se pudieron copiar los archivos (robocopy devolvió $($rc.ExitCode))." }

    Write-Host 'Creando accesos directos...'
    $exe = Join-Path $Destino 'python\LeptonSupress.exe'
    $ico = Join-Path $Destino 'LeptonSupress.ico'
    New-Item -ItemType Directory -Force -Path $CarpetaMenu | Out-Null
    New-Item -ItemType Directory -Force -Path $CarpetaEscritorio | Out-Null
    New-Acceso (Join-Path $CarpetaEscritorio 'Lepton Supress.lnk') $exe '-m lepton_supress' $Destino $ico 'Limpia el micrófono en las llamadas'
    New-Acceso (Join-Path $CarpetaMenu 'Lepton Supress.lnk') $exe '-m lepton_supress' $Destino $ico 'Limpia el micrófono en las llamadas'
    New-Acceso (Join-Path $CarpetaMenu 'Diagnóstico de Lepton Supress.lnk') (Join-Path $Destino 'python\python.exe') "`"$Destino\instalacion\diagnostico.py`"" $Destino $ico 'Prueba el audio y guarda un informe para soporte'
    New-Acceso (Join-Path $CarpetaMenu 'Instrucciones de Lepton Supress.lnk') (Join-Path $Destino 'Guía de Lepton Supress.pdf') '' $Destino '' 'Cómo se usa y qué hacer si algo falla'
    $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    New-Acceso (Join-Path $CarpetaMenu 'Desinstalar Lepton Supress.lnk') $ps "-NoProfile -ExecutionPolicy Bypass -File `"$Destino\instalacion\desinstalar.ps1`"" $env:TEMP $ico 'Saca Lepton Supress de esta computadora'

    Write-Host 'Inicio automático con Windows...'
    $inicio = Set-InicioAutomatico $Destino $exe
    Write-Host "INICIO_AUTOMATICO=$inicio"
    $textoInicio = switch -Wildcard ($inicio) {
        'activado'     { 'Lepton Supress se va a abrir sola al prender la computadora. Se puede cambiar en Ajustes.' }
        'respetado:si' { 'Lepton Supress se va a abrir sola al prender la computadora. Se puede cambiar en Ajustes.' }
        'respetado:no' { 'El inicio automático con Windows quedó apagado, como lo tenías. Se puede cambiar en Ajustes.' }
        default        { 'No se pudo activar que Lepton Supress se abra sola al prender la computadora. Se puede activar en Ajustes.' }
    }

    $textoListo = if ($versionAnterior -and $version -and $versionAnterior -ne $version) {
        "Lepton Supress se actualizó de la versión $versionAnterior a la $version."
    } elseif ($version) {
        "Lepton Supress quedó instalada (versión $version)."
    } else {
        'Lepton Supress quedó instalada.'
    }
    Write-Host ''
    Write-Host $textoListo
    if (-not $SinPreguntas) {
        $msj = "$textoListo`n`nTiene un acceso directo en el Escritorio y en el menú Inicio.`n$textoInicio`n`n" +
               "Recordá: para usarla en las llamadas hace falta el micrófono virtual VB-CABLE (ver la 'Guía de Lepton Supress').`n`n¿La abro ahora?"
        if (Read-SiNo $msj $false) {
            Start-Process -FilePath $exe -ArgumentList '-m', 'lepton_supress' -WorkingDirectory $Destino
        }
    }
    exit 0
} catch {
    $detalle = $_.Exception.Message
    Write-Host "ERROR: $detalle" -ForegroundColor Red
    Show-Aviso "No se pudo instalar Lepton Supress.`n`n$detalle`n`nSi no sabés cómo seguir, mandale una captura de esta ventana a soporte." 'Error'
    exit 1
}
