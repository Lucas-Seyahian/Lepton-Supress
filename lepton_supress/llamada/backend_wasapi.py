"""
Acceso real a la placa de sonido para "Limpiar lo que escucho": PyAudioWPatch.

Por qué esta librería: sounddevice 0.5.6 (la que usa la app para el
micrófono) no trae loopback de WASAPI. PyAudioWPatch (licencia Apache-2.0)
es PyAudio con un PortAudio que sí lo trae: cada salida de Windows aparece
además como un dispositivo de entrada "[Loopback]" que entrega lo que se le
manda a esa salida.

Detalles:
  - Modo compartido de WASAPI: se abre cada aparato con SU frecuencia y SUS
    canales (los de Windows); la conversión a 48 kHz mono la hace formato.py.
  - Muestras en float32 (PortAudio las convierte si la placa usa enteros).
  - Tamaño de bloque "sin especificar": PortAudio entrega/pide lo que use
    Windows (normalmente 10 ms), sin agregar un colchón propio.
  - Los flujos se abren QUIETOS y arrancan con iniciar() (ver camino.py).
  - Si un callback tira un error, se ataja: la placa nunca recibe una excepción.
"""

from __future__ import annotations

import threading
from typing import Callable, List, Optional

import numpy as np

from lepton_supress.audio.dispositivos import normalizar
from lepton_supress.llamada.camino import FormatoFlujo
from lepton_supress.llamada.dispositivos import Salida

SUFIJO_LOOPBACK = "[Loopback]"


class FlujoPyAudio:
    def __init__(self, stream, formato: FormatoFlujo, al_cerrar: Callable[[], None]):
        self._stream = stream
        self.formato = formato
        self._al_cerrar = al_cerrar
        self.errores_callback = 0

    def iniciar(self) -> None:
        self._stream.start_stream()

    def activo(self) -> bool:
        try:
            return bool(self._stream is not None and self._stream.is_active())
        except Exception:
            return False

    def cerrar(self) -> None:
        s, self._stream = self._stream, None
        if s is None:
            return
        try:
            s.stop_stream()
        except Exception:
            pass
        try:
            s.close()
        except Exception:
            pass
        self._al_cerrar()


class BackendWasapi:
    def __init__(self):
        from lepton_supress.llamada.simulado import prohibir_audio_real
        prohibir_audio_real("la placa de sonido")
        import pyaudiowpatch as pa
        self._pa = pa
        self._audio = None
        self._abiertos = 0
        self._candado = threading.Lock()

    # ------------------------------------------------------------ PortAudio
    def _instancia(self, refrescar: bool):
        with self._candado:
            # PortAudio arma la lista una vez; para ver cambios hay que reiniciarlo,
            # y eso solo se puede si no hay nada abierto.
            if self._audio is not None and refrescar and self._abiertos == 0:
                try:
                    self._audio.terminate()
                except Exception:
                    pass
                self._audio = None
            if self._audio is None:
                self._audio = self._pa.PyAudio()
            return self._audio

    def listar_salidas(self, refrescar: bool = True) -> List[Salida]:
        audio = self._instancia(refrescar)
        pa = self._pa
        wasapi = audio.get_host_api_info_by_type(pa.paWASAPI)
        pred = wasapi.get("defaultOutputDevice", -1)
        normales, loopbacks = [], {}
        for d in audio.get_device_info_generator_by_host_api(host_api_index=wasapi["index"]):
            nombre = normalizar(d["name"])
            if d.get("isLoopbackDevice"):
                base = normalizar(nombre.replace(SUFIJO_LOOPBACK, ""))
                loopbacks[base.lower()] = d
            elif int(d["maxOutputChannels"]) > 0:
                normales.append(d)
        salidas = []
        for d in normales:
            nombre = normalizar(d["name"])
            lb = loopbacks.get(nombre.lower())
            salidas.append(Salida(
                indice=int(d["index"]), nombre=nombre, canales=int(d["maxOutputChannels"]),
                frecuencia_hz=int(d["defaultSampleRate"]),
                indice_loopback=int(lb["index"]) if lb else None,
                canales_loopback=int(lb["maxInputChannels"]) if lb else 0,
                frecuencia_loopback_hz=int(lb["defaultSampleRate"]) if lb else 0,
                predeterminada=int(d["index"]) == pred))
        return salidas

    def _abierto(self, n: int) -> None:
        with self._candado:
            self._abiertos += n

    # ------------------------------------------------------------ flujos
    def abrir_captura(self, salida: Salida, al_bloque: Callable[..., None]) -> FlujoPyAudio:
        if salida.indice_loopback is None:
            raise RuntimeError("ese dispositivo no tiene loopback")
        pa = self._pa
        audio = self._instancia(False)
        canales = int(salida.canales_loopback)
        frecuencia = int(salida.frecuencia_loopback_hz or salida.frecuencia_hz)
        flujo: Optional[FlujoPyAudio] = None

        def callback(in_data, frame_count, time_info, status):
            try:
                al_bloque(in_data, int(status or 0))
            except Exception:
                if flujo is not None:
                    flujo.errores_callback += 1
            return (None, pa.paContinue)

        stream = audio.open(format=pa.paFloat32, channels=canales, rate=frecuencia, input=True,
                            input_device_index=int(salida.indice_loopback), frames_per_buffer=0,
                            start=False, stream_callback=callback)
        self._abierto(1)
        formato = FormatoFlujo(frecuencia, canales, "float32",
                               float(stream.get_input_latency() or 0.0))
        flujo = FlujoPyAudio(stream, formato, lambda: self._abierto(-1))
        return flujo

    def abrir_reproduccion(self, salida: Salida, pedir: Callable[[int], np.ndarray]) -> FlujoPyAudio:
        pa = self._pa
        audio = self._instancia(False)
        canales = int(salida.canales)
        frecuencia = int(salida.frecuencia_hz)
        flujo: Optional[FlujoPyAudio] = None

        def callback(in_data, frame_count, time_info, status):
            try:
                datos = np.asarray(pedir(int(frame_count)), dtype=np.float32)
                if datos.shape != (frame_count, canales):
                    datos = np.zeros((frame_count, canales), np.float32)
            except Exception:
                if flujo is not None:
                    flujo.errores_callback += 1
                datos = np.zeros((frame_count, canales), np.float32)
            return (datos.tobytes(), pa.paContinue)

        stream = audio.open(format=pa.paFloat32, channels=canales, rate=frecuencia, output=True,
                            output_device_index=int(salida.indice), frames_per_buffer=0,
                            start=False, stream_callback=callback)
        self._abierto(1)
        formato = FormatoFlujo(frecuencia, canales, "float32",
                               float(stream.get_output_latency() or 0.0))
        flujo = FlujoPyAudio(stream, formato, lambda: self._abierto(-1))
        return flujo

    def cerrar(self) -> None:
        with self._candado:
            a, self._audio = self._audio, None
        if a is not None:
            try:
                a.terminate()
            except Exception:
                pass
