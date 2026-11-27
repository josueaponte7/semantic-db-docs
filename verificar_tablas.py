#!/usr/bin/env python3
"""
Verifica candidatas a documentar contra dos fuentes:
  - pendientes.csv  -> tablas YA documentadas
  - descartar.txt   -> tablas basura (no proponer nunca)

Uso:
    python verificar_tablas.py TABLA1 TABLA2 ...
    python verificar_tablas.py --file candidatas.txt

Salida por tabla: LIBRE / YA / DESCARTE
Comparacion case-insensitive.
"""
import csv, sys, os

CSV = "pendientes.csv"
DESCARTE = "descartar.txt"

def cargar_documentadas():
    if not os.path.exists(CSV):
        print(f"[aviso] no encuentro {CSV}", file=sys.stderr)
        return set()
    with open(CSV, encoding="utf-8-sig") as f:
        return {r["tabla"].strip().lower() for r in csv.DictReader(f, delimiter=";")}

def cargar_descarte():
    if not os.path.exists(DESCARTE):
        print(f"[aviso] no encuentro {DESCARTE}", file=sys.stderr)
        return set()
    with open(DESCARTE, encoding="utf-8") as f:
        return {l.strip().lower() for l in f if l.strip()}

def main():
    args = sys.argv[1:]
    if not args:
        print("uso: python verificar_tablas.py TABLA1 TABLA2 ...  |  --file lista.txt")
        return
    if args[0] == "--file":
        with open(args[1], encoding="utf-8") as f:
            candidatas = [l.strip() for l in f if l.strip()]
    else:
        candidatas = args

    docs = cargar_documentadas()
    desc = cargar_descarte()

    libres = []
    for t in candidatas:
        k = t.strip().lower()
        if k in desc:
            estado = "DESCARTE"
        elif k in docs:
            estado = "YA"
        else:
            estado = "LIBRE"
            libres.append(t)
        print(f"{t:45} -> {estado}")

    print("-" * 60)
    print(f"LIBRES para documentar: {len(libres)}")
    if libres:
        print("  " + "  ".join(libres))

if __name__ == "__main__":
    main()
