<#
  Desinstala Lepton Supress del usuario actual (sin permisos de administrador).

  - Saca la carpeta del programa y los accesos directos (Escritorio y menú Inicio).
  - Deja la configuración del usuario (%APPDATA%\LeptonSupress) salvo que se pida borrarla.
  - Saca SIEMPRE el inicio automático con Windows (--inicio-automatico no), antes de borrar.
  - Si el instalador le había puesto al micrófono virtual el nombre «Lepton Supress» (existe
    nombre_original_microfono.txt), ofrece devolverle el nombre original con
    admin\LeptonSupressAdmin.exe --restaurar-nombre (primero sin cartel de administrador; si
    Windows lo niega, con cartel). VB-CABLE NO se desinstala.

  Parámetros (para pruebas):
    -Destino, -CarpetaEscritorio, -CarpetaMenu, -CarpetaConfig   rutas alternativas
    -SinPreguntas          no muestra ventanas
    -CerrarSinPreguntar    con -SinPreguntas: si la app está abierta, la cierra
    -BorrarConfiguracion   con -SinPreguntas: borra también la configuración
    -RestaurarNombre       con -SinPreguntas: devuelve el nombre original al micrófono virtual
    -AdminDePrueba         otro ayudante (de prueba; parámetros extra en la variable
                           LEPTON_ADMIN_ARGS_PRUEBA); nunca se eleva
#>
param(
    [string]$Destino,
    [string]$CarpetaEscritorio,
    [string]$CarpetaMenu,
    [string]$CarpetaConfig,
    [switch]$SinPreguntas,
    [switch]$CerrarSinPreguntar,
    [switch]$BorrarConfiguracion,
    [switch]$RestaurarNombre,
    [string]$AdminDePrueba,
    [switch]$CopiaTemporal
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'comun.ps1')
$script:SinPreguntas = [bool]$SinPreguntas
$script:CerrarSinPreguntar = [bool]$CerrarSinPreguntar

if (-not $Destino) {
    # Si este script está dentro de una carpeta instalada, esa es la que se desinstala.
    $padre = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $instalada = [IO.Path]::GetFullPath((Get-DestinoPorDefecto))
    if ((Test-CarpetaPrograma $padre) -and ($padre.TrimEnd('\') -ieq $instalada.TrimEnd('\'))) {
        $Destino = $padre
    } else {
        $Destino = $instalada
    }
}
if (-not $CarpetaEscritorio) { $CarpetaEscritorio = Get-EscritorioPorDefecto }
if (-not $CarpetaMenu) { $CarpetaMenu = Get-MenuPorDefecto }
if (-not $CarpetaConfig) { $CarpetaConfig = Join-Path $env:APPDATA 'LeptonSupress' }
$Destino = [IO.Path]::GetFullPath($Destino).TrimEnd('\')

# Si este script corre desde la misma carpeta que hay que borrar, se copia a TEMP y sigue desde ahí.
$aqui = [IO.Path]::GetFullPath($PSScriptRoot)
if (-not $CopiaTemporal -and $aqui.StartsWith($Destino + '\', [StringComparison]::OrdinalIgnoreCase)) {
    $tmp = Join-Path $env:TEMP ('LeptonSupress-desinstalar-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmp | Out-Null
    Copy-Item -LiteralPath (Join-Path $aqui 'desinstalar.ps1'), (Join-Path $aqui 'comun.ps1') -Destination $tmp
    $argumentos = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$tmp\desinstalar.ps1`"",
                    '-Destino', "`"$Destino`"", '-CarpetaEscritorio', "`"$CarpetaEscritorio`"",
                    '-CarpetaMenu', "`"$CarpetaMenu`"", '-CarpetaConfig', "`"$CarpetaConfig`"", '-CopiaTemporal')
    if ($SinPreguntas) { $argumentos += '-SinPreguntas' }
    if ($CerrarSinPreguntar) { $argumentos += '-CerrarSinPreguntar' }
    if ($BorrarConfiguracion) { $argumentos += '-BorrarConfiguracion' }
    if ($RestaurarNombre) { $argumentos += '-RestaurarNombre' }
    if ($AdminDePrueba) { $argumentos += @('-AdminDePrueba', "`"$AdminDePrueba`"") }
    $p = Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList $argumentos `
        -WorkingDirectory $env:TEMP -NoNewWindow -Wait -PassThru
    exit $p.ExitCode
}
Set-Location -LiteralPath $env:TEMP

Write-Host ''
Write-Host '=== Desinstalación de Lepton Supress ==='
Write-Host "Carpeta: $Destino"
Write-Host ''

$codigo = 0
try {
    $hayPrograma = Test-Path -LiteralPath $Destino
    if ($hayPrograma -and -not (Test-CarpetaPrograma $Destino)) {
        throw "La carpeta '$Destino' no parece de Lepton Supress. No se toca."
    }
    if (-not (Read-SiNo '¿Querés desinstalar Lepton Supress de esta computadora?' $true)) {
        Write-Host 'No se desinstaló nada.'
        exit 0
    }
    if ($hayPrograma -and -not (Close-LeptonSupress $Destino 'desinstalarla' (Join-Path $Destino 'python\LeptonSupress.exe'))) {
        Show-Aviso 'No se desinstaló porque Lepton Supress sigue abierta. Cerrala y probá de nuevo.' 'Warning'
        exit 2
    }

    # Inicio automático con Windows: se saca siempre (lo hace la propia app).
    $exeApp = Join-Path $Destino 'python\LeptonSupress.exe'
    if (Test-Path -LiteralPath $exeApp) {
        Write-Host 'Sacando el inicio automático con Windows...'
        $r = Invoke-InicioAutomatico $Destino $exeApp 'no'
        if ($r.Codigo -ne 0) { Write-Host "  Aviso: no se pudo sacar el inicio automático ($($r.Texto))." }
    }

    # Nombre del micrófono virtual: solo si el instalador lo había cambiado.
    $avisoNombre = ''
    $archivoOriginal = Join-Path $Destino 'nombre_original_microfono.txt'
    $admin = if ($AdminDePrueba) { $AdminDePrueba } else { Join-Path $Destino 'admin\LeptonSupressAdmin.exe' }
    if ((Test-Path -LiteralPath $archivoOriginal) -and (Test-Path -LiteralPath $admin)) {
        $original = "$(Get-Content -LiteralPath $archivoOriginal -Encoding UTF8 -TotalCount 1)".Trim()
        if (-not $original) { $original = 'CABLE Output' }
        $restaurar = if ($SinPreguntas) { [bool]$RestaurarNombre } else {
            Read-SiNo ("El micrófono virtual se llama «Lepton Supress» (lo cambió el instalador).`n`n" +
                       "¿Le devuelvo su nombre original («$original»)?") $true
        }
        if ($restaurar) {
            $argsAdmin = '--restaurar-nombre'
            if ($AdminDePrueba -and $env:LEPTON_ADMIN_ARGS_PRUEBA) { $argsAdmin += " $env:LEPTON_ADMIN_ARGS_PRUEBA" }
            $c = Invoke-AdminLepton $admin $argsAdmin $false
            if ($c -eq 3 -and -not $AdminDePrueba) {
                Write-Host 'Windows pide permiso de administrador para devolverle el nombre...'
                $c = Invoke-AdminLepton $admin $argsAdmin $true
            }
            Write-Host "  (ayudante del nombre: código $c)"
            if ($c -eq 0) {
                $avisoNombre = "El micrófono virtual volvió a llamarse «$original».`n`n"
            } else {
                $avisoNombre = "No se pudo devolverle al micrófono virtual su nombre original. Si querés hacerlo a mano: " +
                               "Configuración > Sistema > Sonido > en 'Entrada' tocá «Lepton Supress» > 'Cambiar nombre' y escribí $original.`n`n"
            }
        } else {
            $avisoNombre = "El micrófono virtual sigue llamándose «Lepton Supress». Si querés devolverle el nombre a mano: " +
                           "Configuración > Sistema > Sonido > en 'Entrada' tocá «Lepton Supress» > 'Cambiar nombre' y escribí $original.`n`n"
        }
    }

    # Accesos directos: el del Escritorio solo si apunta a esta instalación.
    $escritorio = Join-Path $CarpetaEscritorio 'Lepton Supress.lnk'
    if (Test-Path -LiteralPath $escritorio) {
        $apunta = Get-DestinoDeAcceso $escritorio
        if ($apunta -and $apunta.StartsWith($Destino + '\', [StringComparison]::OrdinalIgnoreCase)) {
            Remove-Item -LiteralPath $escritorio -Force
        }
    }
    if (Test-Path -LiteralPath $CarpetaMenu) {
        Remove-Item -LiteralPath $CarpetaMenu -Recurse -Force
    }

    if ($hayPrograma) {
        Write-Host 'Borrando archivos...'
        Remove-Item -LiteralPath $Destino -Recurse -Force
    }

    $borrarCfg = [bool]$BorrarConfiguracion
    if (-not $SinPreguntas -and (Test-Path -LiteralPath $CarpetaConfig)) {
        $borrarCfg = Read-SiNo ("¿Borrar también tu configuración de Lepton Supress (micrófono elegido, calibración de la voz)?`n`n" +
                                "Si pensás volver a instalarla, tocá 'No'.") $false
    }
    if ($borrarCfg -and (Test-Path -LiteralPath $CarpetaConfig)) {
        Remove-Item -LiteralPath $CarpetaConfig -Recurse -Force
        Write-Host 'Configuración borrada.'
    }

    $avisoCable = "El micrófono virtual VB-CABLE NO se desinstala: es un programa aparte, de VB-Audio, y puede que lo uses para otras cosas.`n" +
                  "Si querés sacarlo: abrí su instalador oficial (VBCABLE_Setup_x64.exe, de https://vb-audio.com/Cable/) con 'Ejecutar como administrador', " +
                  "elegí la opción para quitar el driver y reiniciá la computadora."
    Write-Host 'Lepton Supress quedó desinstalada.'
    Write-Host ($avisoNombre + $avisoCable)
    Show-Aviso ("Lepton Supress quedó desinstalada.`n`n" + $avisoNombre + $avisoCable)
} catch {
    $codigo = 1
    $detalle = $_.Exception.Message
    Write-Host "ERROR: $detalle" -ForegroundColor Red
    Show-Aviso "No se pudo desinstalar Lepton Supress.`n`n$detalle" 'Error'
}
if ($CopiaTemporal) {
    # Se borra la copia temporal de este script (ya está cargado en memoria).
    Remove-Item -LiteralPath $PSScriptRoot -Recurse -Force -ErrorAction SilentlyContinue
}
exit $codigo
