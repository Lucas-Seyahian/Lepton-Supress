"""
Lo agrega el empaquetado de Lepton Supress (se copia a python\\Lib\\site-packages).

Cuando la app se abre sin consola (LeptonSupress.exe = pythonw), Python deja sys.stdout y
sys.stderr en None. Algunas librerías no lo toleran: por ejemplo DeepFilterNet (motor
"calidad") configura su registro con loguru sobre sys.stdout y falla con
"Cannot log to objects of type 'NoneType'", y el audio pasa sin limpiar.
Acá, si no hay consola, esas salidas se mandan a "ningún lado" (os.devnull).
Con consola (python.exe) no cambia nada.
"""

import os
import sys

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
