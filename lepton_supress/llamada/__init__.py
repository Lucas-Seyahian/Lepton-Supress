"""
Limpiar lo que LLEGA de la llamada (la voz de la otra persona). VERSIÓN DE PRUEBA.

Idea (aprobada, sin probar todavía en una llamada real):
  1. Los parlantes internos de la notebook quedan silenciados y se usan como
     "parlante de paso": en Meet o Zoiper se elige esa salida.
  2. El programa escucha por loopback de WASAPI lo que se manda a esos
     parlantes (Windows lo entrega ANTES del volumen y del silencio).
  3. Lo pasa a 48 kHz mono, lo limpia con los motores de siempre (solo ruido,
     sin la compuerta de voces) y lo reproduce en los auriculares de verdad.

Partes (núcleo reutilizable para la versión 1.2.0):
  formato.py         conversión de formatos (canales, frecuencia, enteros/float)
  dispositivos.py    salidas de Windows y reglas de origen/destino
  camino.py          captura -> limpieza -> colchón -> reproducción, y medidas
  backend_wasapi.py  acceso real a la placa (PyAudioWPatch)
  silencio.py        silenciar el parlante de paso y dejarlo como estaba
  informe.py         informe .txt sin audio ni datos personales
  sesion.py          junta todo (lo usa la ventana)
  ventana.py         ventana de prueba (python -m lepton_supress.llamada)

No toca la app principal ni su configuración.
"""
