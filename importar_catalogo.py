#!/usr/bin/env python3
"""
Descarga el catálogo de títulos de TMDB y lo guarda en peliculas.db (tabla 'catalogo').

Es el archivo diario oficial de IDs: unas 1.000.000 de películas con su título.
No trae carátulas ni géneros: esos datos se piden solo cuando añades una película.

Uso:
  python3 importar_catalogo.py

Solo usa la biblioteca estándar de Python. No necesita clave.
"""
import gzip
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta

DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(DIR, "peliculas.db")
LOTE = 10000


def abrir_archivo_diario():
    hoy = date.today()
    for dias in range(1, 8):  # prueba desde ayer hacia atrás
        d = hoy - timedelta(days=dias)
        url = f"https://files.tmdb.org/p/exports/movie_ids_{d:%m_%d_%Y}.json.gz"
        try:
            resp = urllib.request.urlopen(url, timeout=60)
            print(f"Usando el archivo del {d:%d/%m/%Y}")
            return resp
        except urllib.error.HTTPError:
            continue
    sys.exit("No encuentro el archivo de TMDB de los últimos días. Prueba más tarde.")


def main():
    resp = abrir_archivo_diario()
    con = sqlite3.connect(DB)
    con.execute("DROP TABLE IF EXISTS catalogo")
    con.execute("CREATE TABLE catalogo (id INTEGER PRIMARY KEY, titulo TEXT NOT NULL, popularidad REAL)")

    total = 0
    lote = []
    for linea in gzip.GzipFile(fileobj=resp):
        datos = json.loads(linea)
        if datos.get("adult"):
            continue  # saltamos las películas para adultos
        lote.append((datos["id"], datos.get("original_title") or "(sin título)", datos.get("popularity") or 0))
        if len(lote) >= LOTE:
            con.executemany("INSERT OR REPLACE INTO catalogo VALUES (?, ?, ?)", lote)
            con.commit()
            total += len(lote)
            lote = []
            print(f"{total} títulos guardados...")

    if lote:
        con.executemany("INSERT OR REPLACE INTO catalogo VALUES (?, ?, ?)", lote)
        total += len(lote)
    con.commit()
    con.close()
    print(f"Listo. {total} títulos en el catálogo.")


if __name__ == "__main__":
    main()
