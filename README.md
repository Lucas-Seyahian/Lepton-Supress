# Lepton Supress

Programa para Windows que limpia el micrófono en vivo durante las llamadas (Meet, Zoom, Teams, OBS).
Saca el ruido de fondo y deja la voz de quien habla.
Desde la versión 1.2.0 también puede limpiar **lo que llega** de la llamada («Limpiar lo que escucho»):
le saca el ruido de fondo a la voz de la otra persona y la manda limpia a los auriculares.
Se hizo para uso interno de la oficina de Lepton Sistemas. No se vende.

Está hecho en Python 3.11 con PySide6 (la ventana) y DeepFilterNet (el motor que limpia el sonido).
La voz limpia les llega a los otros programas a través del micrófono virtual **VB-CABLE**.

> Este repositorio es público, y por eso **no incluye el paquete de VB-CABLE**:
> hay que bajarlo aparte para poder armar el instalador. Ver el aviso de VB-CABLE más abajo.


## Qué hay en cada carpeta

| Carpeta | Qué tiene |
|---|---|
| `lepton_supress\` | El código del programa. Adentro está también el modelo de DeepFilterNet3 (`motores\modelos\`, unos 8 MB): sin él no anda el motor "calidad". El archivo `motores\modelos\ORIGEN.txt` dice de dónde salió y su licencia. |
| `pruebas\` | Pruebas automáticas (`audio\`, `motores\`, `llamada\`, `ui\`) y las capturas de pantalla (`ui\capturas\`) que usa la guía. |
| `empaquetado\` | Todo lo que arma el instalador: `armar.py`, las dos pruebas del instalador, el código del instalador `.exe` y del ayudante (`instalador_exe\`), los scripts de instalación (`instalacion\`) y el LEEME. En `terceros\` va el paquete oficial de VB-CABLE, que no está en el repositorio (ver abajo). |
| `NOVEDADES.txt` y `actualizacion.json` (en la raíz) | Lo que trae cada versión (se escribe a mano) y el archivo que lee la app para avisar de versiones nuevas (lo arma `empaquetado\publicar.py`). |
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
| `Lepton Supress - Para repartir\` | La carpeta de entrega (instalador completo de unos 223 MB + guía). El instalador completo lleva VB-CABLE adentro: se reparte solo dentro de la oficina. (El de actualización, sin VB-CABLE, va adjunto a los Releases de GitHub: ver "Cómo sacar una versión nueva".) |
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
.venv\Scripts\python.exe -m pytest pruebas\llamada -q
.venv\Scripts\python.exe -m pytest pruebas\ui -q
```

- No abren ventanas (dibujan en memoria) y usan audio falso.
- Las pruebas que abren el micrófono y los parlantes de verdad (`pruebas\audio\test_reales.py`)
  se saltean solas. Solo corren si antes se pone `$env:LEPTON_REALES = "1"`.
- Las pruebas de la ventana usan una clave de registro de prueba
  (`HKCU\Software\LeptonSupress_pruebas\...`) y la borran al terminar. No tocan el inicio automático real.
- Las de «Limpiar lo que escucho» (`pruebas\llamada\` y la tarjeta en `pruebas\ui\`) usan aparatos,
  audio y control de volumen **simulados**: nunca silencian ni abren un aparato real. Sus `conftest.py`
  ponen `LEPTON_SUPRESS_SIN_AUDIO_REAL=1`, que hace fallar cualquier acceso real a la placa o al volumen
  (también en el proceso aparte que lanzan).
- Ninguna prueba sale a internet: las de actualizaciones usan una red falsa o un servidor dentro de la
  misma PC (127.0.0.1), y `pruebas\ui\conftest.py` frena cualquier otra conexión.


## Cómo sacar una versión nueva

Desde la versión 1.1.0, Lepton Supress **avisa sola** cuando hay una versión nueva y se actualiza
con un clic. Para eso, cada versión se publica así: un **instalador de actualización** (sin VB-CABLE)
adjunto a un "Release" de GitHub, y el archivo **`actualizacion.json`** (en la raíz del repositorio)
que dice cuál es la última versión, qué trae y dónde bajarla. La app lee ese archivo de
`https://raw.githubusercontent.com/Lucas-Seyahian/Lepton-Supress/main/actualizacion.json`.

Hay **dos instaladores** y no se mezclan:

| Instalador | Para qué | ¿Se publica en GitHub? |
|---|---|---|
| `distribucion\Instalar Lepton Supress.exe` (completo, con VB-CABLE) | Instalar por primera vez en una PC. | **No.** Lleva VB-CABLE adentro: se reparte solo dentro de la oficina. |
| `distribucion\LeptonSupress-Actualizacion-N.N.N.exe` (sin VB-CABLE) | Lo baja la app sola para actualizarse. | **Sí**, como adjunto del Release `vN.N.N`. |

Todos los comandos se corren en PowerShell, parado en la carpeta del proyecto.

1. **Escribir las novedades** en `NOVEDADES.txt` (en la raíz del proyecto): una sección con el número
   nuevo entre corchetes, por ejemplo `[1.2.0]`, y abajo una línea por novedad que empiece con `- `.
   Frases cortas y sin palabras técnicas: es lo que la gente lee en el aviso "Qué trae".
   (Las instrucciones están al principio del mismo archivo.)

2. **Subir el número de versión** en `lepton_supress\version.py` (es el único lugar donde está escrito;
   de ahí lo toman la app, el Diagnóstico, los instaladores, `armar.py` y `publicar.py`).
   Son tres números, por ejemplo `1.2.3`: el tercero se sube cuando solo se arreglan cosas (1.0.0 → 1.0.1),
   el segundo cuando hay funciones nuevas (1.0.1 → 1.1.0) y el primero cuando hay cambios grandes (1.1.0 → 2.0.0).
   Tiene que ser **mayor** que la última publicada: la app nunca ofrece volver a una versión anterior.

3. **Correr las pruebas** (ver la sección anterior). Tienen que pasar todas.
   Si cambiaron pantallas o algo que la guía describe, regenerar la guía ANTES de armar
   (`armar.py` mete el PDF de la guía adentro de los instaladores):
   ```powershell
   .venv\Scripts\python.exe pruebas\ui\generar_capturas.py 1
   .venv\Scripts\python.exe pruebas\ui\generar_capturas.py 1.5
   .venv\Scripts\python.exe guia\armar_guia.py
   ```
   (el texto está en `guia\guia.html`; el PDF queda en `guia\Guía de Lepton Supress.pdf`).

4. **Armar los dos instaladores**, en este orden:
   ```powershell
   .venv\Scripts\python.exe empaquetado\armar.py
   .venv\Scripts\python.exe empaquetado\probar_distribucion.py
   .venv\Scripts\python.exe empaquetado\armar.py --actualizacion
   .venv\Scripts\python.exe empaquetado\probar_instalador_exe.py
   ```
   - El primero deja el completo en `distribucion\Instalar Lepton Supress.exe`.
   - `probar_distribucion.py` prueba la carpeta que dejó el primero (por eso va antes del segundo armado).
   - El tercero deja el de actualización en `distribucion\LeptonSupress-Actualizacion-N.N.N.exe`
     (uno no pisa al otro).
   - `probar_instalador_exe.py` prueba el completo y, además, la actualización de punta a punta con un
     servidor dentro de la misma PC (sin internet).
     Conviene pasarle `--desde "<instalador completo de la versión anterior>.exe"` (guardá una copia antes
     de pisarlo en la carpeta de entrega): así la actualización se prueba desde la versión anterior de verdad.
   Las pruebas instalan en una carpeta temporal y borran todo al final. Tienen que dar 0 mal.
   **Ver el aviso de abajo antes de correrlas.**
   Si algo no está bien (falta la guía, el paquete de VB-CABLE no es el esperado, quedó un texto
   sin completar, etc.) `armar.py` se frena y lo dice.

5. **Preparar `actualizacion.json`:**
   ```powershell
   .venv\Scripts\python.exe empaquetado\publicar.py
   ```
   Toma el instalador de actualización y las novedades, y agrega la versión nueva en `actualizacion.json`
   (número, fecha, novedades, dirección de descarga, tamaño y huella SHA-256). Lo valida con las mismas
   reglas que usa la app. **No sube nada a internet**: al final muestra los dos pasos que siguen.

6. **Crear el Release en GitHub** (en la página del repositorio: *Releases* → *Draft a new release*):
   - etiqueta: `vN.N.N` (la misma versión, con una `v` adelante; por ejemplo `v1.1.0`);
   - adjuntar el archivo `distribucion\LeptonSupress-Actualizacion-N.N.N.exe`, **con ese nombre exacto**
     (la dirección que escribió `publicar.py` lo busca así);
   - en la descripción se pueden pegar las mismas novedades;
   - publicarlo. **El instalador completo NO se adjunta.**

7. **Recién después, subir el código y `actualizacion.json`:**
   ```powershell
   git add -A
   git commit -m "Versión N.N.N: qué se cambió, en pocas palabras"
   git tag vN.N.N
   git push
   git push origin vN.N.N
   ```
   Desde que `actualizacion.json` está en GitHub, las apps instaladas ven la versión nueva (revisan un rato
   después de abrirse y una vez por día). Si se subiera antes del Release, la app avisaría de una versión que
   todavía no se puede bajar (no se rompe nada: dice que no pudo bajarla, pero confunde).
   (Si el Release se creó desde la página, puede que la etiqueta ya exista: en ese caso no hace falta `git tag`.)

8. **Copiar a la carpeta de entrega** (`Lepton Supress - Para repartir\`), para las PCs nuevas:
   - `distribucion\Instalar Lepton Supress.exe`
   - `guia\Guía de Lepton Supress.pdf`
   Conviene guardar una copia de cada instalador repartido, con la fecha en el nombre de la carpeta.

**Qué ve la gente:** un aviso en la ventana, en el menú del ícono junto al reloj y un globo; el aviso muestra
qué trae la versión nueva y tres botones: "Actualizar ahora", "Más tarde" y "No avisarme de esta versión".
Al tocar "Actualizar ahora", la app baja el instalador de actualización, controla que llegó entero y sin
cambios (tamaño y SHA-256), y lo abre: cierra Lepton Supress, instala encima conservando la configuración
(no toca VB-CABLE ni el nombre del micrófono virtual), la vuelve a abrir y avisa "Lepton Supress se actualizó
a la versión N.N.N.". Sin permisos de administrador. Una copia que no se instaló con el instalador avisa
igual, pero no se puede actualizar sola.

Los usuarios con una versión anterior a la 1.1.0 no reciben avisos: a ellos hay que pasarles el
instalador completo (se ejecuta encima del viejo; no hace falta desinstalar).

### Formato de `actualizacion.json`

Lo escribe `publicar.py`; no hace falta tocarlo a mano. Es así (la versión más nueva primero):

```json
{
  "formato": 1,
  "versiones": [
    {
      "version": "1.1.0",
      "fecha": "2026-12-14",
      "novedades": ["Frase simple.", "Otra frase simple."],
      "url": "https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/v1.1.0/LeptonSupress-Actualizacion-1.1.0.exe",
      "tamano": 234567890,
      "sha256": "64 letras y números (0-9, a-f)"
    }
  ]
}
```

- `formato`: siempre `1`.
- `version`: tres números (`N.N.N`). `fecha`: año-mes-día.
- `novedades`: de 1 a 30 frases, de hasta 300 letras cada una, en una sola línea.
- `url`: tiene que empezar con `https://github.com/Lucas-Seyahian/Lepton-Supress/releases/download/v<versión>/`
  y terminar en `.exe`. Cualquier otra dirección se rechaza.
- `tamano` (en bytes, entre 1 MB y 600 MB) y `sha256`: los del archivo exacto adjunto al Release. Si lo que
  baja la app no coincide, lo borra y no lo abre.
- Se dejan también las versiones anteriores: a quien se salteó versiones se le muestran juntas las novedades
  de todas las que le faltan.
- Si el archivo tiene cualquier cosa rara (falta un dato, está mal escrito, una dirección de otro sitio),
  la app lo ignora entero y no avisa nada.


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

«Limpiar lo que escucho» no: en esas pruebas la copia instalada usa aparatos y volumen **simulados**
(variable `LEPTON_SUPRESS_LLAMADA_PRUEBAS=1`, que solo vale junto con la clave de registro de pruebas,
igual que la de actualizaciones), y `probar_instalador_exe.py` además pone `LEPTON_SUPRESS_SIN_AUDIO_REAL=1`.
`probar_distribucion.py` sí **lista** las salidas reales (solo lee: no abre ni silencia nada) para
comprobar que PyAudioWPatch anda dentro del instalador.

### Paquetes de otros autores que van dentro del instalador

Además de los que ya estaban (DeepFilterNet, PyTorch, PySide6, etc.), desde la 1.2.0 va
**PyAudioWPatch 0.2.12.9** (licencia Apache-2.0; su texto viaja en su carpeta `dist-info`), que trae
adentro **PortAudio** (de Ross Bencina y Phil Burk, licencia estilo MIT). Lo usa «Limpiar lo que escucho»
para escuchar el parlante de paso.
La versión de prueba usaba también `soxr` para cambiar la frecuencia del audio; como su licencia es LGPL,
se reemplazó por un cambio de frecuencia propio (`lepton_supress\llamada\formato.py`) y `soxr` **no**
va en el instalador (sigue en `requirements.txt` porque lo usa `herramientas\procesar_archivo.py`).

### Finales de línea

El archivo `.gitattributes` le dice a git que no cambie nunca los finales de línea.
Hay scripts `.cmd` y `.ps1` y controles de integridad que dependen de los bytes exactos de los archivos.
No lo borres.

### Contacto de soporte

El contacto que ven los usuarios ("si necesitás ayuda, preguntale a...") está en dos lugares:

- `Textos.Soporte` en `empaquetado\instalador_exe\Instalador.cs` (para el instalador; `armar.py` lo copia al LEEME).
- La guía, `guia\guia.html` (las partes marcadas con el comentario `SOPORTE`). Después de cambiarla hay que volver a armar el PDF.
