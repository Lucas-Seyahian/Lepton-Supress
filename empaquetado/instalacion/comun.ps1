# Funciones que comparten instalar.ps1 y desinstalar.ps1 (Lepton Supress).
# No escribe el registro directamente: el inicio automático lo maneja la propia app
# (LeptonSupress.exe -m lepton_supress --inicio-automatico si|no|estado), y el nombre del micrófono
# virtual, el ayudante admin\LeptonSupressAdmin.exe.

$script:NombreApp = 'Lepton Supress'
$script:Marca = 'LEPTON_SUPRESS.txt'   # archivo que identifica una carpeta de programa de Lepton Supress

function Get-DestinoPorDefecto {
    Join-Path $env:LOCALAPPDATA 'Programs\LeptonSupress'
}

function Get-MenuPorDefecto {
    Join-Path ([Environment]::GetFolderPath('Programs')) 'Lepton Supress'
}

function Get-EscritorioPorDefecto {
    [Environment]::GetFolderPath('Desktop')
}

$script:HayVentanas = $false
try {
    Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
    $script:HayVentanas = $true
} catch { }

function Show-Aviso([string]$Texto, [string]$Icono = 'Information') {
    if ($script:SinPreguntas) { Write-Host $Texto; return }
    if ($script:HayVentanas) {
        [void][System.Windows.Forms.MessageBox]::Show($Texto, $script:NombreApp, 'OK', $Icono)
    } else {
        Write-Host $Texto
        [void](Read-Host 'Apretá Enter para seguir')
    }
}

function Read-SiNo([string]$Texto, [bool]$PorDefecto) {
    if ($script:SinPreguntas) { return $PorDefecto }
    if ($script:HayVentanas) {
        $r = [System.Windows.Forms.MessageBox]::Show($Texto, $script:NombreApp, 'YesNo', 'Question')
        return ($r -eq [System.Windows.Forms.DialogResult]::Yes)
    }
    $r = Read-Host "$Texto (S/N)"
    return ($r -match '^[sS]')
}

function Get-ProcesosDe([string]$Carpeta) {
    # Procesos que corren desde la carpeta del programa (la ventana y el proceso de audio).
    $c = [IO.Path]::GetFullPath($Carpeta).TrimEnd('\') + '\'
    @(Get-Process -ErrorAction SilentlyContinue | Where-Object {
        try { $_.Path -and $_.Path.StartsWith($c, [StringComparison]::OrdinalIgnoreCase) } catch { $false }
    })
}

function Wait-SinProcesos([string]$Carpeta, [int]$Segundos) {
    for ($i = 0; $i -lt ($Segundos * 4); $i++) {
        if ((Get-ProcesosDe $Carpeta).Count -eq 0) { return $true }
        Start-Sleep -Milliseconds 250
    }
    return ((Get-ProcesosDe $Carpeta).Count -eq 0)
}

function Close-LeptonSupress([string]$Carpeta, [string]$Para, [string]$ExeSalir) {
    # Devuelve $true si quedó cerrada (o no estaba abierta).
    # 1) Se le pide a la app que se cierre sola (LeptonSupress.exe -m lepton_supress --salir),
    #    igual que "Salir" del ícono junto al reloj. 2) Solo si eso no alcanza, se pregunta y
    #    recién entonces se terminan los procesos.
    $procesos = Get-ProcesosDe $Carpeta
    if ($procesos.Count -eq 0) { return $true }
    if ($ExeSalir -and (Test-Path -LiteralPath $ExeSalir)) {
        Write-Host 'Lepton Supress está abierta: se le pide que se cierre...'
        try {
            $p = Start-Process -FilePath $ExeSalir -ArgumentList '-m', 'lepton_supress', '--salir' `
                -WorkingDirectory (Split-Path -Parent (Split-Path -Parent $ExeSalir)) -Wait -PassThru
            Write-Host "  (respuesta de la app: $($p.ExitCode))"
        } catch { Write-Host "  (no se pudo pedir el cierre: $($_.Exception.Message))" }
        # El proceso de audio puede tardar unos segundos más en terminar.
        if (Wait-SinProcesos $Carpeta 15) { Write-Host 'Lepton Supress se cerró.'; return $true }
    }
    $procesos = Get-ProcesosDe $Carpeta
    $msj = "Lepton Supress sigue abierta y no se pudo cerrar sola. Hay que cerrarla para $Para.`n`n" +
           "Si estás en una llamada, tocá 'No', terminá la llamada y volvé a empezar.`n`n" +
           "¿La cierro a la fuerza ahora?"
    if (-not (Read-SiNo $msj $script:CerrarSinPreguntar)) { return $false }
    foreach ($p in $procesos) { try { $p.Kill() } catch { } }
    for ($i = 0; $i -lt 40; $i++) {
        if ((Get-ProcesosDe $Carpeta).Count -eq 0) { return $true }
        Start-Sleep -Milliseconds 250
    }
    return ((Get-ProcesosDe $Carpeta).Count -eq 0)
}

function Get-VersionDe([string]$Carpeta) {
    # Número de versión del version.txt de esa carpeta ('' si no está o no tiene el formato N.N.N).
    $archivo = Join-Path $Carpeta 'version.txt'
    try {
        if (Test-Path -LiteralPath $archivo) {
            $v = ([IO.File]::ReadAllText($archivo)).Trim()
            if ($v -match '^\d+\.\d+\.\d+$') { return $v }
        }
    } catch { }
    return ''
}

function Test-CarpetaPrograma([string]$Carpeta) {
    Test-Path -LiteralPath (Join-Path $Carpeta $script:Marca)
}

function New-Acceso([string]$Archivo, [string]$Destino, [string]$Argumentos, [string]$CarpetaTrabajo,
                    [string]$Icono, [string]$Descripcion) {
    $shell = New-Object -ComObject WScript.Shell
    $lnk = $shell.CreateShortcut($Archivo)
    $lnk.TargetPath = $Destino
    if ($Argumentos) { $lnk.Arguments = $Argumentos }
    if ($CarpetaTrabajo) { $lnk.WorkingDirectory = $CarpetaTrabajo }
    if ($Icono) { $lnk.IconLocation = "$Icono,0" }
    if ($Descripcion) { $lnk.Description = $Descripcion }
    $lnk.Save()
}

function Invoke-Programa([string]$Exe, [string]$Argumentos, [string]$Carpeta, [int]$Segundos = 120) {
    # Corre un programa sin ventana y devuelve @{ Codigo; Salida }. Codigo -1 = no se pudo / no terminó.
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo($Exe, $Argumentos)
        $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
        $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
        if ($Carpeta) { $psi.WorkingDirectory = $Carpeta }
        $p = [System.Diagnostics.Process]::Start($psi)
        $salida = $p.StandardOutput.ReadToEndAsync(); $errores = $p.StandardError.ReadToEndAsync()
        if (-not $p.WaitForExit($Segundos * 1000)) { return @{ Codigo = -1; Salida = 'no terminó a tiempo' } }
        return @{ Codigo = $p.ExitCode; Salida = ($salida.Result + $errores.Result).Trim() }
    } catch {
        return @{ Codigo = -1; Salida = $_.Exception.Message }
    }
}

function Invoke-InicioAutomatico([string]$Destino, [string]$Exe, [string]$Pedido) {
    # Pedido: si | no | estado. Lo hace la app instalada (tiene que ser LeptonSupress.exe de la instalación).
    $r = Invoke-Programa $Exe "-m lepton_supress --inicio-automatico $Pedido" $Destino 60
    $ultima = (@($r.Salida -split "`r?`n") | Where-Object { $_ } | Select-Object -Last 1)
    Write-Host "  (inicio automático '$Pedido': código $($r.Codigo), '$ultima')"
    return @{ Codigo = $r.Codigo; Texto = "$ultima" }
}

function Set-InicioAutomatico([string]$Destino, [string]$Exe) {
    # Primera instalación: se activa siempre. Actualización (ya está la marca): se respeta lo que
    # haya elegido el usuario en Ajustes, sin tocar nada.
    $marca = Join-Path $Destino 'inicio_automatico.txt'
    if (Test-Path -LiteralPath $marca) {
        $r = Invoke-InicioAutomatico $Destino $Exe 'estado'
        if ($r.Codigo -eq 0 -and $r.Texto -eq 'si') { return 'respetado:si' }
        if ($r.Codigo -eq 0 -and $r.Texto -eq 'no') { return 'respetado:no' }
        return "error:$($r.Texto)"
    }
    $r = Invoke-InicioAutomatico $Destino $Exe 'si'
    if ($r.Codigo -eq 0 -and $r.Texto -eq 'si') {
        Set-Content -LiteralPath $marca -Encoding UTF8 -Value @(
            'Lepton Supress: el instalador ya activó una vez el inicio automático con Windows.',
            'Mientras este archivo exista, al actualizar se respeta lo que el usuario elija en Ajustes.',
            "Fecha: $(Get-Date -Format 'yyyy-MM-dd HH:mm')")
        return 'activado'
    }
    return "error:$($r.Texto)"
}

# Códigos de admin\LeptonSupressAdmin.exe (ver LeptonSupressAdmin.cs): 0 bien, 1 uso incorrecto,
# 2 no está el micrófono, 3 acceso denegado (solo este justifica reintentar con administrador),
# 4 otra falla de escritura, 5 paquete alterado, 6 no abrió el setup, 7 error inesperado.
function Invoke-AdminLepton([string]$Exe, [string]$Argumentos, [bool]$Elevar) {
    # Devuelve el código del ayudante; -1223 si se canceló el cartel de administrador; -1 si no abrió.
    try {
        if ($Elevar) {
            $p = Start-Process -FilePath $Exe -ArgumentList $Argumentos -Verb RunAs -Wait -PassThru -ErrorAction Stop
        } else {
            $p = Start-Process -FilePath $Exe -ArgumentList $Argumentos -Wait -PassThru -WindowStyle Hidden -ErrorAction Stop
        }
        return $p.ExitCode
    } catch {
        $e = $_.Exception
        while ($e -and -not ($e -is [System.ComponentModel.Win32Exception])) { $e = $e.InnerException }
        if ($e -and $e.NativeErrorCode -eq 1223) { return -1223 }
        Write-Host "  (no se pudo abrir el ayudante: $($_.Exception.Message))"
        return -1
    }
}

function Get-DestinoDeAcceso([string]$Archivo) {
    try { (New-Object -ComObject WScript.Shell).CreateShortcut($Archivo).TargetPath } catch { '' }
}
