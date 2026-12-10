"""
Servicio de audio en vivo de Lepton Supress.

Uso desde la ventana:

    from lepton_supress.audio import ClienteServicio
    servicio = ClienteServicio()          # no abre nada todavía
    servicio.listar_dispositivos()        # micrófonos y salidas (WASAPI)
    servicio.iniciar(cfg)                 # no bloquea: mirar servicio.estado()
    servicio.aplicar(cfg_nueva)           # cambios en caliente
    servicio.calibrar(cfg, 20, al_progreso, al_terminar)   # avisos en OTRO hilo
    servicio.detener()
    servicio.cerrar()                     # al salir de la app

Ver cliente.py para los detalles (hilos de los avisos, requisito de
`if __name__ == "__main__":`).
"""

from lepton_supress.audio.cliente import ClienteServicio

__all__ = ["ClienteServicio"]
