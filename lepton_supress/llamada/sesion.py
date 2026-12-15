"""
Sesión de "Limpiar lo que escucho": junta el camino del audio (camino.py), el
silencio del parlante de paso (silencio.py) y el informe.

La usa el proceso de la llamada (trabajador.py). No depende de Qt: se prueba
entera con un backend de audio falso y una API de volumen falsa.
"""

from __future__ import annotations

import collections
import time
from dataclasses import asdict
from typing import Callable, List, Optional

from lepton_supress.contrato import MOTOR_CALIDAD
from lepton_supress.llamada import informe
from lepton_supress.llamada.camino import CaminoLlamada, ErrorCamino, Medidas
from lepton_supress.audio.dispositivos import normalizar
from lepton_supress.llamada.dispositivos import (Salida, TipoSalida, candidatos_paso,
                                                 describir_tipo, mismo_dispositivo,
                                                 salidas_para_auriculares, salidas_para_paso,
                                                 sugerir_auriculares, sugerir_paso, tipo_leido)
from lepton_supress.llamada.silencio import ApiVolumen, ErrorVolumen, GuardiaSilencio

MS_POR_CUADRO_LENTO = 7.0     # igual que el micrófono (servicio.py)


def aviso_silencio_quitado(nombre: str) -> str:
    return (f"Se volvió a activar el sonido de «{nombre}» (por ejemplo desde el ícono de "
            "volumen): la llamada también se está escuchando por esos parlantes. Tocá "
            "«Silenciarlo de nuevo».")


def aviso_no_se_pudo_silenciar(nombre: str) -> str:
    """Texto para la persona. El detalle técnico va aparte, al informe (Diagnóstico)."""
    return (f"No pude silenciar «{nombre}», así que la llamada también se va a escuchar "
            f"por esos parlantes. Silencialo a mano desde el ícono de volumen de Windows.")


def aviso_es_predeterminada(nombre_corto: str) -> str:
    return (f"«{nombre_corto}» es la salida principal de Windows: los sonidos de otros "
            "programas también van a pasar por acá y los vas a escuchar en los auriculares.")


def leer_salidas(backend, api_volumen, refrescar: bool = True,
                 anotar: Optional[Callable[[str], None]] = None) -> List[Salida]:
    """Lista de salidas con el tipo que dice Windows. SOLO LEE (no silencia ni abre nada)."""
    salidas = backend.listar_salidas(refrescar)
    leer = getattr(api_volumen, "propiedades", None)
    if leer is None:
        return salidas
    try:
        props = leer()
    except Exception as e:  # noqa: BLE001
        if anotar:
            anotar(f"No se pudo leer el tipo de las salidas: {type(e).__name__}: {e}")
        return salidas
    por_nombre = {normalizar(n).lower(): p for n, p in props.items()}
    for s in salidas:
        p = por_nombre.get(normalizar(s.nombre).lower())
        if p is not None:
            s.tipo = TipoSalida(forma=p.get("forma"), interna=p.get("interna"),
                                bus=p.get("bus"), adaptador=p.get("adaptador"))
    return salidas


class SesionLlamada:
    def __init__(self, backend, api_volumen: Optional[ApiVolumen],
                 fabrica_cadena: Optional[Callable] = None, ruta_marca: Optional[str] = None,
                 usar_mmcss: bool = True, reloj: Callable[[], float] = time.perf_counter):
        self.backend = backend
        self.camino = CaminoLlamada(backend, fabrica_cadena=fabrica_cadena, usar_mmcss=usar_mmcss,
                                    reloj=reloj)
        self.api_volumen = api_volumen
        self.guardia = GuardiaSilencio(api_volumen, ruta_marca) if api_volumen is not None else None
        self.salidas: List[Salida] = []
        self.eventos = collections.deque(maxlen=300)
        self.aviso_silencio: Optional[str] = None     # no se pudo silenciar / se lo sacaron
        self.silencio_quitado = False
        self.error: Optional[str] = None              # por qué se apagó
        self.info_proceso: dict = {}
        self._ultimas_medidas: Optional[Medidas] = None
        self._maximos = {"ms_peor": 0.0, "latencia_ms": 0.0}
        self._t_prendido: Optional[float] = None
        self._segundos_prendido = 0.0

    # ------------------------------------------------------------ registro
    def anotar(self, mensaje: str) -> None:
        self.eventos.append(f"{time.strftime('%H:%M:%S')} {mensaje}")

    # ------------------------------------------------------------ dispositivos
    def actualizar_salidas(self) -> List[Salida]:
        refrescar = not self.camino.activo
        try:
            self.salidas = leer_salidas(self.backend, self.api_volumen, refrescar, self.anotar)
        except Exception as e:  # noqa: BLE001
            self.anotar(f"No se pudo leer la lista de dispositivos: {type(e).__name__}: {e}")
            raise
        return self.salidas

    def opciones_paso(self) -> List[Salida]:
        return salidas_para_paso(self.salidas)

    def opciones_auriculares(self, paso: Optional[Salida]) -> List[Salida]:
        return salidas_para_auriculares(self.salidas, paso)

    def sugerencia_paso(self) -> Optional[Salida]:
        return sugerir_paso(self.salidas)

    def sugerencia_auriculares(self, paso: Optional[Salida]) -> Optional[Salida]:
        return sugerir_auriculares(self.salidas, paso)

    # ------------------------------------------------------------ prender / apagar
    def restaurar_pendiente(self) -> Optional[str]:
        if self.guardia is None:
            return None
        msg = self.guardia.restaurar_pendiente()
        if msg:
            self.anotar(msg)
        return msg

    def prender(self, paso: Optional[Salida], auriculares: Optional[Salida],
                motor: str = MOTOR_CALIDAD, sin_limpiar: bool = False) -> Optional[str]:
        """Devuelve None si arrancó, o el motivo por el que no (para mostrar)."""
        self.error = None
        self.aviso_silencio = None
        self.silencio_quitado = False
        try:
            self.camino.arrancar(paso, auriculares, motor, sin_limpiar)
        except ErrorCamino as e:
            self.error = str(e)
            self.anotar(f"No arrancó: {e}")
            return self.error
        self._t_prendido = time.monotonic()
        self.anotar(f"Prendido. Paso: «{paso.nombre}». Auriculares: «{auriculares.nombre}». "
                    f"Motor: {motor}. Sin limpiar: {'sí' if sin_limpiar else 'no'}.")
        m = self.camino.medidas()
        self.anotar(f"Formato del loopback: {m.formato_captura}. "
                    f"Formato de los auriculares: {m.formato_salida}.")
        if self.guardia is None:
            self.aviso_silencio = aviso_no_se_pudo_silenciar(paso.nombre)
            self.anotar(f"{self.aviso_silencio} (Detalle: control de volumen no disponible.)")
        else:
            try:
                self.guardia.silenciar(paso.nombre)
                self.anotar(f"Parlante de paso silenciado (antes estaba "
                            f"{'silenciado' if self.guardia.estaba_silenciado else 'con sonido'}).")
            except (ErrorVolumen, OSError) as e:
                self.aviso_silencio = aviso_no_se_pudo_silenciar(paso.nombre)
                self.anotar(f"{self.aviso_silencio} (Detalle: {e})")
        return None

    def apagar(self, motivo: str = "Apagado por la persona.") -> Optional[str]:
        """Apaga y devuelve el silencio. Devuelve un aviso si no pudo restaurar."""
        estaba = self.camino.activo
        if estaba:
            self._ultimas_medidas = self.camino.medidas()
        self.camino.parar()
        if self._t_prendido is not None:
            self._segundos_prendido += time.monotonic() - self._t_prendido
            self._t_prendido = None
        aviso = None
        if self.guardia is not None and self.guardia.activa:
            aviso = self.guardia.restaurar()
            self.anotar(aviso or "Parlante de paso: quedó como estaba antes.")
        if estaba:
            self.anotar(motivo)
        self.silencio_quitado = False
        return aviso

    def cambiar_motor(self, motor: str) -> None:
        if motor != self.camino.motor:
            self.anotar(f"Motor cambiado a: {motor}.")
        self.camino.cambiar_motor(motor)

    def poner_sin_limpiar(self, valor: bool) -> None:
        if bool(valor) != self.camino.sin_limpiar:
            self.anotar("Escuchar sin limpiar: " + ("sí." if valor else "no."))
        self.camino.poner_sin_limpiar(valor)

    def volver_a_silenciar(self) -> Optional[str]:
        if self.guardia is None or not self.guardia.activa:
            return None
        try:
            self.guardia.volver_a_silenciar()
        except Exception as e:  # noqa: BLE001
            aviso = aviso_no_se_pudo_silenciar(self.camino.paso.nombre if self.camino.paso
                                               else "?")
            self.anotar(f"{aviso} (Detalle: {e})")
            return aviso
        self.silencio_quitado = False
        self.aviso_silencio = None
        self.anotar("Parlante de paso silenciado de nuevo.")
        return None

    def cerrar(self) -> Optional[str]:
        aviso = self.apagar("Cerrado.")
        try:
            self.backend.cerrar()
        except Exception:
            pass
        return aviso

    # ------------------------------------------------------------ cada 100 ms
    def revisar(self) -> Medidas:
        """Vigila los aparatos y el silencio. Lo llama la ventana unas 10 veces por segundo."""
        motivo = self.camino.vigilar()
        if motivo:
            self.error = motivo
            self.anotar(motivo)
            aviso = self.apagar("Se apagó solo.")
            if aviso:
                self.error = f"{motivo} {aviso}"
        m = self.camino.medidas()
        if m.activo:
            self._maximos["ms_peor"] = max(self._maximos["ms_peor"], m.ms_peor)
            self._maximos["latencia_ms"] = max(self._maximos["latencia_ms"], m.latencia_ms)
            self._ultimas_medidas = m
        return m

    def revisar_silencio(self) -> None:
        """Más espaciado (cada ~1 s): pregunta a Windows si sigue silenciado."""
        if self.guardia is None or not self.guardia.activa or not self.camino.activo:
            return
        sigue = self.guardia.sigue_silenciado()
        if sigue is False and not self.silencio_quitado:
            self.silencio_quitado = True
            paso = self.camino.paso
            self.aviso_silencio = aviso_silencio_quitado(paso.nombre if paso else "?")
            self.anotar(self.aviso_silencio)
        elif sigue is True and self.silencio_quitado:
            self.silencio_quitado = False
            self.aviso_silencio = None
            self.anotar("El parlante de paso volvió a estar silenciado.")

    def avisos(self, m: Medidas) -> List[str]:
        """Avisos para mostrar mientras está prendido (además del error)."""
        lista = []
        if not m.activo:
            return lista
        if self.aviso_silencio:
            lista.append(self.aviso_silencio)
        if m.error_motor:
            lista.append(m.error_motor)
        elif m.pasando_sin_limpiar and m.atrasados:
            lista.append("La computadora no llegó a tiempo y algunos pedacitos pasaron sin "
                         "limpiar." + (" Probá «Liviano»." if m.motor == MOTOR_CALIDAD else ""))
        elif m.cuadros_medidos >= 300 and m.ms_mediana > MS_POR_CUADRO_LENTO:
            lista.append("Esta computadora va justa con este motor."
                         + (" Probá «Liviano»." if m.motor == MOTOR_CALIDAD else ""))
        paso = self.camino.paso
        if paso is not None and paso.predeterminada:
            lista.append(aviso_es_predeterminada(paso.nombre))
        return lista

    # ------------------------------------------------------------ informe
    def datos_informe(self) -> dict:
        datos = {}
        salidas = {}
        for s in self.salidas:
            marcas = []
            if s.predeterminada:
                marcas.append("predeterminada")
            if s.cable_virtual:
                marcas.append("cable virtual")
            if s.virtual_de_terceros:
                marcas.append("virtual de otra marca")
            if not s.tiene_loopback:
                marcas.append("sin loopback")
            t = s.tipo
            salidas[s.nombre] = {
                "tipo detectado": describir_tipo(s),
                "código de tipo (form factor)": t.forma if t and t.forma is not None else "-",
                "adaptador": (t.adaptador if t and t.adaptador else "-"),
                "formato": (f"{s.frecuencia_hz} Hz, {s.canales} canales"
                            + (f"; loopback {s.frecuencia_loopback_hz} Hz, "
                               f"{s.canales_loopback} canales" if s.tiene_loopback else "")),
                "marcas": ", ".join(marcas) or "-",
            }
        datos["Salidas de Windows"] = salidas or {"(sin leer)": "-"}
        candidatos = candidatos_paso(self.salidas)
        sug = sugerir_paso(self.salidas)
        lista_paso = salidas_para_paso(self.salidas)
        datos["Sugerencia del parlante de paso"] = {
            "cómo se eligió": ("por tipo (parlantes internos de la PC)"
                               if lista_paso and all(tipo_leido(s) for s in lista_paso)
                               else "por descarte de nombres (Windows no dijo el tipo)"),
            "candidatos": ", ".join(s.nombre for s in candidatos) or "ninguno",
            "sugerido": sug.nombre if sug else "ninguno (la persona elige)",
        }
        paso, aur = self.camino.paso, self.camino.auriculares
        datos["Elección"] = {
            "parlante de paso": paso.nombre if paso else "-",
            "mis auriculares": aur.nombre if aur else "-",
            "mismo aparato": mismo_dispositivo(paso, aur),
            "silencio del parlante de paso": (
                "a cargo del programa" if self.guardia is not None and self.guardia.activa
                else "no está a cargo"),
            "estaba silenciado antes de prender": (
                self.guardia.estaba_silenciado if self.guardia is not None
                and self.guardia.activa else "-"),
            "alguien le sacó el silencio": self.silencio_quitado,
        }
        actual = self.camino.datos_informe() if self.camino.activo else None
        if actual:
            datos["Medidas (ahora)"] = actual
        elif self._ultimas_medidas is not None:
            m = self._ultimas_medidas
            datos["Medidas (al apagar)"] = {k: v for k, v in asdict(m).items()}
        segundos = self._segundos_prendido + (
            time.monotonic() - self._t_prendido if self._t_prendido is not None else 0.0)
        datos["Resumen"] = {
            "segundos prendido en total": round(segundos, 1),
            "peor ms por cuadro visto": self._maximos["ms_peor"],
            "mayor retraso estimado visto (ms)": self._maximos["latencia_ms"],
        }
        if self.info_proceso:
            datos["Rendimiento del proceso"] = dict(self.info_proceso)
        return datos

    def texto_informe(self) -> str:
        return informe.armar_texto(self.datos_informe(), list(self.eventos))

    def guardar_informe(self, ruta: Optional[str] = None) -> str:
        """Deja el último informe (lo lee el Diagnóstico). Devuelve la ruta."""
        return informe.guardar_ultimo(self.texto_informe(), ruta)
