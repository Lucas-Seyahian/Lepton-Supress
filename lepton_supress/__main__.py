"""Permite abrir la app con:  python -m lepton_supress  [--simulado]"""

import multiprocessing
import sys

if __name__ == "__main__":
    # El servicio de audio lanza un proceso aparte (modo "spawn"): este
    # resguardo evita que ese proceso vuelva a abrir la ventana, y
    # freeze_support() hace falta cuando la app se empaqueta como .exe.
    multiprocessing.freeze_support()
    from lepton_supress.app import main
    sys.exit(main())
