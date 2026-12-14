"""
"Limpiar lo que escucho": limpia lo que LLEGA de la llamada (la voz de la otra persona).

Cómo funciona:
  1. Un "parlante de paso" (en general, los parlantes de la computadora) queda
     silenciado: en Meet o Zoiper se elige esa salida.
  2. El programa escucha por loopback de WASAPI lo que se manda a ese parlante
     (Windows lo entrega ANTES del volumen y del silencio).
  3. Lo pasa a 48 kHz mono, lo limpia con los motores de siempre (solo ruido,
     sin la compuerta de voces) y lo reproduce en los auriculares de verdad.

Partes:
  formato.py         conversión de formatos (canales, frecuencia, enteros/float)
  dispositivos.py    salidas de Windows y reglas de origen/destino
  camino.py          captura -> limpieza -> colchón -> reproducción, y medidas
  backend_wasapi.py  acceso real a la placa (PyAudioWPatch)
  silencio.py        silenciar el parlante de paso y dejarlo como estaba
  informe.py         informe .txt sin audio ni datos personales (va al Diagnóstico)
  sesion.py          junta todo
  estado.py          la "foto" que el proceso le manda a la ventana
  trabajador.py      el PROCESO APARTE donde corre el audio de la llamada
  cliente.py         lo que usa la ventana para manejar ese proceso
  simulado.py        aparatos simulados (demostración, pruebas, instalador de prueba)

La tarjeta de la ventana está en lepton_supress/ui/llamada.py.
"""
