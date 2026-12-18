#!/usr/bin/env python3
"""
Importa películas desde TMDB a una base de datos SQLite (peliculas.db).

Uso (en Linux/Proxmox):
  export TMDB_KEY="tu_clave_v3"
  python3 importar_tmdb.py --paginas 50

Uso (en Windows, PowerShell):
  $env:TMDB_KEY="tu_clave_v3"
  python .\\importar_tmdb.py --paginas 50

Solo usa la biblioteca estándar de Python: no hay que instalar nada.
Cada página trae 20 películas. TMDB permite como máximo 500 páginas (10.000 películas).
"""
import argparse
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import json

API = "https://api.themoviedb.org/3"


def pedir(ruta, clave, **params):
    params["api_key"] = clave
    url = f"{API}{ruta}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def crear_tabla(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS peliculas (
            id              INTEGER PRIMARY KEY,
            titulo          TEXT NOT NULL,
            titulo_original TEXT,
            anio            INTEGER,
            sinopsis        TEXT,
            poster          TEXT,
            nota            REAL,
            popularidad     REAL,
            generos         TEXT
        )""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_titulo ON peliculas(titulo)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_anio ON peliculas(anio)")


def main():
    ap = argparse.ArgumentParser(description="Importa películas de TMDB a SQLite")
    ap.add_argument("--paginas", type=int, default=10,
                    help="cuántas páginas descargar (20 películas cada una, máximo 500)")
    ap.add_argument("--desde", type=int, default=1,
                    help="página por la que empezar (útil para continuar una importación)")
    ap.add_argument("--db", default="peliculas.db", help="archivo de la base de datos")
    a = ap.parse_args()

    clave = os.environ.get("TMDB_KEY")
    if not clave:
        sys.exit("Falta la variable TMDB_KEY con tu clave de TMDB.")
    if not 1 <= a.paginas <= 500:
        sys.exit("--paginas debe estar entre 1 y 500.")

    con = sqlite3.connect(a.db)
    crear_tabla(con)

    total = 0
    for pagina in range(a.desde, a.desde + a.paginas):
        try:
            datos = pedir(
                "/discover/movie", clave,
                language="es-ES",
                sort_by="popularity.desc",
                include_adult="false",
                page=pagina,
                **{"vote_count.gte": 20},  # descarta películas con muy pocos votos
            )
        except urllib.error.HTTPError as e:
            print(f"Error en la página {pagina} (HTTP {e.code}). "
                  f"Para continuar luego usa --desde {pagina}.")
            break

        filas = []
        for m in datos.get("results", []):
            fecha = m.get("release_date") or ""
            anio = int(fecha[:4]) if fecha[:4].isdigit() else None
            filas.append((
                m["id"],
                m.get("title") or m.get("original_title") or "(sin título)",
                m.get("original_title"),
                anio,
                m.get("overview"),
                m.get("poster_path"),
                m.get("vote_average"),
                m.get("popularity"),
                ",".join(str(g) for g in m.get("genre_ids", [])),
            ))

        con.executemany("INSERT OR REPLACE INTO peliculas VALUES (?,?,?,?,?,?,?,?,?)", filas)
        con.commit()
        total += len(filas)
        print(f"Página {pagina}: {len(filas)} películas (total {total})")

        if pagina >= datos.get("total_pages", 0):
            break
        time.sleep(0.25)  # pausa corta para no saturar la API

    con.close()
    print(f"Listo. {total} películas guardadas en {a.db}")


if __name__ == "__main__":
    main()
