# Lepton Supress

Programa para Windows que limpia el micrófono en vivo durante las llamadas (Meet, Zoom, Teams, OBS).
Saca el ruido de fondo y deja la voz de quien habla.
Se hizo para uso interno de la oficina de Lepton Sistemas. No se vende.

Está hecho en Python 3.11 con PySide6 (la ventana) y DeepFilterNet (el motor que limpia el sonido).
La voz limpia les llega a los otros programas a través del micrófono virtual **VB-CABLE**.

> Este repositorio es público, y por eso **no incluye el paquete de VB-CABLE**:
> hay que bajarlo aparte para poder armar el instalador. Ver el aviso de VB-CABLE más abajo.


## Qué hay en cada carpeta

| Carpeta | Qué tiene |
|---|---|
| `lepton_supress\` | El código del programa. Adentro está también el modelo de DeepFilterNet3 (`motores\modelos\`, unos 8 MB): sin él no anda el motor "calidad". El archivo `motores\modelos\ORIGEN.txt` dice de dónde salió y su licencia. |
| `pruebas\` | Pruebas automáticas (`audio\`, `motores\`, `ui\`) y las capturas de pantalla (`ui\capturas\`) que usa la guía. |
| `empaquetado\` | Todo lo que arma el instalador: `armar.py`, las dos pruebas del instalador, el código del instalador `.exe` y del ayudante (`instalador_exe\`), los scripts de instalación (`instalacion\`) y el LEEME. En `terceros\` va el paquete oficial de VB-CABLE, que no está en el repositorio (ver abajo). |
| `guia\` | La guía para los usuarios: `guia.html` (el texto), `armar_guia.py` (la convierte en PDF) y el PDF ya armado. |
| `recursos\` | Íconos y logo que usa el programa. |
| `recursos_marca\` | Logo original de Lepton Sistemas. |
| `herramientas\` | Scripts sueltos para medir y probar (no son parte del programa). |


## Qué NO está en el repositorio (y por qué)

| Qué | Por qué |
|---|---|
| `.venv\` | El entorno de Python con todos los paquetes (unos 2 GB). Se recrea con `requirements.txt`. |
| `.uv_python\` | El Python 3.11 "standalone" que bajó `uv`. Se vuelve a bajar. |
| `distribucion\` | Lo que fabrica `armar.py` (más de 1 GB). Se regenera cada vez que se arma. |
| `Lepton Supress - Para repartir\` | La carpeta de entrega (instalador de unos 223 MB + guía). GitHub no acepta archivos de más de 100 MB, y además el instalador lleva VB-CABLE adentro: se reparte solo dentro de la oficina. |
| `empaquetado\terceros\VBCABLE_Driver_Pack46.zip` | El paquete de VB-CABLE es de VB-Audio y no se reparte desde acá. Se baja de su página oficial (ver "Preparar una PC"). |
| `__pycache__\`, `*.pyc`, `.pytest_cache\` | Archivos temporales que Python crea solo. |


## Preparar una PC para trabajar en el proyecto

Hace falta:

- Windows de 64 bits.
- Git.
- `uv` (el programa que se usó para bajar Python y crear el entorno).
- El compilador de C# que ya trae Windows (`C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe`).
  `armar.py` lo usa para fabricar el instalador `.exe` y el ayudante del micrófono.

Pasos, en PowerShell, parado en la carpeta del proyecto:

```powershell
# 1) Bajar el mismo Python que se usó (3.11.16) dentro de la carpeta del proyecto
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.uv_python"
uv python install 3.11.16

# 2) Crear el entorno .venv con ese Python
uv venv .venv --python 3.11.16

# 3) Instalar los paquetes con las versiones exactas
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
```

Importante: `armar.py` copia **el Python sobre el que está hecho `.venv`** adentro del instalador
(lo saca de `.venv\pyvenv.cfg`). Por eso el entorno tiene que estar hecho con el Python
"standalone" de `uv`, no con otro Python instalado en la PC.

Si se mueve la carpeta del proyecto, hay que borrar `.venv` y volver a hacer los pasos 2 y 3.

Para poder armar el instalador falta un paso más: bajar el paquete **VBCABLE_Driver_Pack46.zip**
de la página oficial de VB-Audio (https://vb-audio.com/Cable/) y guardarlo, sin abrirlo ni cambiarle
el nombre, en `empaquetado\terceros\`. `armar.py` controla que sea exactamente ese paquete
(huella SHA-256 `BC44E8974191A5A2427D6C979E2DAB08DBB09925F3F435DFA2F0BA3E45B6EB90`).


## Cómo correr las pruebas

Desde la carpeta del proyecto:

```powershell
.venv\Scripts\python.exe -m pytest pruebas\motores -q
.venv\Scripts\python.exe -m pytest pruebas\audio -q
.venv\Scripts\python.exe -m pytest pruebas\ui -q
```

- No abren ventanas (dibujan en memoria) y usan audio falso.
- Las pruebas que abren el micrófono y los parlantes de verdad (`pruebas\audio\test_reales.py`)
  se saltean solas. Solo corren si antes se pone `$env:LEPTON_REALES = "1"`.
- Las pruebas de la ventana usan una clave de registro de prueba
  (`HKCU\Software\LeptonSupress_pruebas\...`) y la borran al terminar. No tocan el inicio automático real.


## Cómo sacar una versión nueva

Todos los comandos se corren en PowerShell, parado en la carpeta del proyecto.

1. **Hacer el cambio** en el código (o en la guía, o en el instalador).

2. **Subir el número de versión** en `lepton_supress\version.py` (es el único lugar donde está escrito;
   de ahí lo toman la app, el Diagnóstico, el instalador y `armar.py`). Se hace ANTES de armar.
   Son tres números, por ejemplo `1.2.3`: el tercero se sube cuando solo se arreglan cosas (1.0.0 → 1.0.1),
   el segundo cuando hay funciones nuevas (1.0.1 → 1.1.0) y el primero cuando hay cambios grandes (1.1.0 → 2.0.0).

3. **Correr las pruebas** (ver la sección anterior). Tienen que pasar todas.

4. **Regenerar la guía, si cambió algo que la guía describe.**
   Se hace ANTES de armar, porque `armar.py` mete el PDF de la guía adentro del instalador.
   - Si cambiaron pantallas, primero se regeneran las capturas. La guía usa capturas al 100 % y al 150 %,
     así que se corre dos veces:
     ```powershell
     .venv\Scripts\python.exe pruebas\ui\generar_capturas.py 1
     .venv\Scripts\python.exe pruebas\ui\generar_capturas.py 1.5
     ```
   - Si hace falta, se corrige el texto en `guia\guia.html`.
   - Después se arma el PDF:
     ```powershell
     .venv\Scripts\python.exe guia\armar_guia.py
     ```
     Queda en `guia\Guía de Lepton Supress.pdf`.

5. **Armar el instalador:**
   ```powershell
   .venv\Scripts\python.exe empaquetado\armar.py
   ```
   Siempre toma el código actual. Deja el instalador en `distribucion\Instalar Lepton Supress.exe`.
   Si algo no está bien (falta la guía, el paquete de VB-CABLE no es el esperado, quedó un texto
   sin completar, etc.) se frena y lo dice.

6. **Correr las dos pruebas del instalador:**
   ```powershell
   .venv\Scripts\python.exe empaquetado\probar_distribucion.py
   .venv\Scripts\python.exe empaquetado\probar_instalador_exe.py
   ```
   Instalan en una carpeta temporal, prueban instalar, actualizar y desinstalar, y borran todo al final.
   Al terminar muestran cuántas cosas dieron bien y cuántas mal: tiene que dar 0 mal.
   **Ver el aviso de abajo antes de correrlas.**

7. **Copiar a la carpeta de entrega** (`Lepton Supress - Para repartir\`):
   - `distribucion\Instalar Lepton Supress.exe`
   - `guia\Guía de Lepton Supress.pdf`

8. **Guardar el cambio en git, marcar la versión y subirlo:**
   ```powershell
   git add -A
   git commit -m "Qué se cambió, en pocas palabras"
   git tag v1.0.0
   git push
   git push origin v1.0.0
   ```
   `git tag` le pone al commit una etiqueta con el número de versión (el mismo de `lepton_supress\version.py`,
   con una `v` adelante): así después se puede saber qué código tenía cada versión repartida.

9. **Repartir el instalador dentro de la oficina** (por Slack o una carpeta compartida),
   junto con la guía. Como este repositorio es público, el instalador NO se publica acá
   como "Release": lleva VB-CABLE adentro, y eso no se puede repartir públicamente.
   Conviene guardar una copia de cada instalador repartido, con la fecha en el nombre de la carpeta.

10. **Los usuarios ejecutan el instalador nuevo encima del viejo.**
   El instalador se da cuenta de que ya estaba instalado y lo actualiza:
   cierra Lepton Supress si está abierta, reemplaza los archivos del programa
   y respeta lo que cada uno eligió sobre el inicio automático.
   No hace falta desinstalar antes.


## Avisos importantes

### VB-CABLE (licencia)

VB-CABLE **no es parte de Lepton Supress**. Es un producto de VB-Audio (www.vb-cable.com).
El instalador que se reparte en la oficina trae su paquete oficial tal cual, sin cambios.
Este repositorio **no lo incluye**: se baja aparte y se guarda en
`empaquetado\terceros\VBCABLE_Driver_Pack46.zip` (esa ruta está en `.gitignore`).

- VB-CABLE es "donationware": se usa gratis y su autor agradece las donaciones.
- VB-Audio pide que el uso profesional o en empresas se pague con una licencia.
  Ver https://vb-audio.com/Services/licensing.htm
- El `readme.txt` que viene dentro del paquete tiene condiciones para incluirlo
  dentro del instalador de otro programa. Conviene leerlas.

Por eso el paquete no se sube a este repositorio, y el instalador ya armado
(que sí lo lleva adentro) **no se publica acá**: se reparte solo dentro de la oficina.

`armar.py` y el instalador controlan que el paquete sea exactamente el oficial
(huella SHA-256 y firma digital de VB-Audio). Si se cambia el paquete por otra versión,
hay que actualizar esas huellas en `empaquetado\armar.py` y en
`empaquetado\instalador_exe\LeptonSupressAdmin.cs`; si no, el armado se frena.

### Las pruebas del instalador usan el audio real de la PC

`probar_distribucion.py` y `probar_instalador_exe.py` instalan una copia de prueba y **la abren**
(sin ventana a la vista). Esa copia arranca con el servicio de audio de verdad, así que puede
tomar los dispositivos de sonido reales de la PC mientras dura la prueba.
No las corras en medio de una llamada.

### Finales de línea

El archivo `.gitattributes` le dice a git que no cambie nunca los finales de línea.
Hay scripts `.cmd` y `.ps1` y controles de integridad que dependen de los bytes exactos de los archivos.
No lo borres.

### Contacto de soporte

El contacto que ven los usuarios ("si necesitás ayuda, preguntale a...") está en dos lugares:

- `Textos.Soporte` en `empaquetado\instalador_exe\Instalador.cs` (para el instalador; `armar.py` lo copia al LEEME).
- La guía, `guia\guia.html` (las partes marcadas con el comentario `SOPORTE`). Después de cambiarla hay que volver a armar el PDF.
