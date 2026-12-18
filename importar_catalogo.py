#!/usr/bin/env python3
"""
Descarga el catálogo de títulos de TMDB y lo guarda en peliculas.db (tabla 'catalogo').

Baja dos listas oficiales y diarias de TMDB:
- películas (unas 1.000.000)
- series (cientos de miles)

Solo guarda títulos: las fichas completas (carátula, año, género) se piden
al servidor cuando buscas o añades cada una.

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
LISTAS = [
    ("pelicula", "movie_ids_"),
    ("serie", "tv_series_ids_"),
]


def abrir_archivo_diario(prefijo):
    hoy = date.today()
    for dias in range(1, 8):  # prueba desde ayer hacia atrás
        d = hoy - timedelta(days=dias)
        url = f"https://files.tmdb.org/p/exports/{prefijo}{d:%m_%d_%Y}.json.gz"
        try:
            resp = urllib.request.urlopen(url, timeout=60)
            print(f"  Usando el archivo del {d:%d/%m/%Y}")
            return resp
        except urllib.error.HTTPError:
            continue
    sys.exit(f"No encuentro el archivo {prefijo} de los últimos días. Prueba más tarde.")


def importar_lista(con, tipo, prefijo):
    resp = abrir_archivo_diario(prefijo)
    total = 0
    lote = []
    for linea in gzip.GzipFile(fileobj=resp):
        datos = json.loads(linea)
        if datos.get("adult"):
            continue  # saltamos el contenido para adultos
        titulo = datos.get("original_title") or datos.get("original_name") or "(sin título)"
        lote.append((tipo, datos["id"], titulo, datos.get("popularity") or 0))
        if len(lote) >= LOTE:
            con.executemany("INSERT OR REPLACE INTO catalogo VALUES (?, ?, ?, ?)", lote)
            con.commit()
            total += len(lote)
            lote = []
            print(f"  {total} títulos...")
    if lote:
        con.executemany("INSERT OR REPLACE INTO catalogo VALUES (?, ?, ?, ?)", lote)
        total += len(lote)
    con.commit()
    return total


def main():
    con = sqlite3.connect(DB)
    con.execute("DROP TABLE IF EXISTS catalogo")
    con.execute(
        "CREATE TABLE catalogo (tipo TEXT NOT NULL, id INTEGER NOT NULL, "
        "titulo TEXT NOT NULL, popularidad REAL, PRIMARY KEY (tipo, id))")
    con.execute(
        "CREATE TABLE IF NOT EXISTS series (id INTEGER PRIMARY KEY, titulo TEXT, anio INTEGER, "
        "sinopsis TEXT, poster TEXT, nota REAL, popularidad REAL, generos TEXT)")

    for tipo, prefijo in LISTAS:
        print(f"Bajando el catálogo de {'películas' if tipo == 'pelicula' else 'series'}...")
        total = importar_lista(con, tipo, prefijo)
        print(f"Listo: {total} títulos de {tipo}.")

    con.close()
    print("Catálogo completo guardado.")


if __name__ == "__main__":
    main()
