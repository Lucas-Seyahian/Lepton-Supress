"""
Corre un módulo guardando lo que imprime en un archivo (para LeptonSupress.exe, que no tiene
consola). Lo usa probar_distribucion.py:

    LeptonSupress.exe capturar_salida.py SALIDA.txt MODULO [argumentos...]
"""

import runpy
import sys
import traceback


def main():
    salida, modulo, *resto = sys.argv[1:]
    codigo = 0
    with open(salida, "w", encoding="utf-8") as f:
        sys.stdout = sys.stderr = f
        sys.argv = [modulo] + resto
        try:
            runpy.run_module(modulo, run_name="__main__", alter_sys=True)
        except SystemExit as e:
            codigo = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        except Exception:
            traceback.print_exc()
            codigo = 1
        f.write(f"\n[codigo de salida: {codigo}]\n")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
