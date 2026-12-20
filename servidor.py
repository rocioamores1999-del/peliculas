#!/usr/bin/env python3
"""
Servidor de la app de películas y series.

- Sirve index.html en http://IP_DEL_CONTENEDOR:8080
- /api/buscar?q=texto&tipo=pelicula|serie   busca en tus fichas y en el catálogo de títulos
- /api/completar?id=N&tipo=pelicula|serie   si no tiene ficha, la pide a TMDB y la guarda
- /api/estado   GET lee tus listas, POST las guarda en estado.json

La clave de TMDB se lee del archivo clave.txt (o de la variable TMDB_KEY).
Solo usa la biblioteca estándar de Python.
"""
import json
import os
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(DIR, "peliculas.db")
ESTADO = os.path.join(DIR, "estado.json")
INDEX = os.path.join(DIR, "index.html")
CLAVE = os.path.join(DIR, "clave.txt")
PORT = 8080
MAX_BYTES = 5_000_000
POSTER = "https://image.tmdb.org/t/p/w342"
TIPOS = ("pelicula", "serie")

GENEROS = {
    28: "Acción", 12: "Aventura", 16: "Animación", 35: "Comedia", 80: "Crimen",
    99: "Documental", 18: "Drama", 10751: "Familiar", 14: "Fantasía", 36: "Historia",
    27: "Terror", 10402: "Música", 9648: "Misterio", 10749: "Romance",
    878: "Ciencia ficción", 53: "Suspense", 10752: "Bélica", 37: "Western",
}

ESTADO_VACIO = {"items": [], "torneos": [], "juego": None}


def leer_clave():
    if os.path.exists(CLAVE):
        with open(CLAVE, encoding="utf-8") as f:
            return f.read().strip()
    return os.environ.get("TMDB_KEY", "").strip()


def asegurar_series(con):
    con.execute(
        "CREATE TABLE IF NOT EXISTS series (id INTEGER PRIMARY KEY, titulo TEXT, anio INTEGER, "
        "sinopsis TEXT, poster TEXT, nota REAL, popularidad REAL, generos TEXT)")
    for tabla in ("peliculas", "series"):
        columnas = [r[1] for r in con.execute(f"PRAGMA table_info({tabla})")]
        if columnas and "reparto" not in columnas:
            con.execute(f"ALTER TABLE {tabla} ADD COLUMN reparto TEXT")


def tabla_de(tipo):
    return "series" if tipo == "serie" else "peliculas"


def nombres_generos(ids_texto):
    ids = (ids_texto or "").split(",")
    return [GENEROS[int(x)] for x in ids if x.strip().isdigit() and int(x) in GENEROS]


def fila_a_item(f, tipo):
    reparto = None if f["reparto"] is None else [x for x in f["reparto"].split(",") if x]
    return {
        "title": f["titulo"],
        "year": str(f["anio"]) if f["anio"] else "",
        "poster": POSTER + f["poster"] if f["poster"] else "",
        "generos": nombres_generos(f["generos"]),
        "reparto": reparto,
        "tmdbId": f["id"],
        "completa": True,
        "tipo": tipo,
    }


def buscar(q, tipo):
    tabla = tabla_de(tipo)
    tipo_catalogo = tipo  # en el catálogo se guardan como 'pelicula' o 'serie'
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    try:
        asegurar_series(con)
        filas = con.execute(
            f"SELECT id, titulo, anio, poster, generos, reparto FROM {tabla} "
            "WHERE titulo LIKE ? ORDER BY popularidad DESC LIMIT 20",
            (f"%{q}%",),
        ).fetchall()
        resultado = [fila_a_item(f, tipo) for f in filas]
        falta = 20 - len(resultado)
        if falta > 0:
            try:
                solo_titulo = con.execute(
                    "SELECT id, titulo FROM catalogo WHERE tipo = ? AND titulo LIKE ? "
                    f"AND id NOT IN (SELECT id FROM {tabla}) "
                    "ORDER BY popularidad DESC LIMIT ?",
                    (tipo_catalogo, f"%{q}%", falta),
                ).fetchall()
            except sqlite3.OperationalError:
                solo_titulo = []  # todavía no has bajado el catálogo
            resultado += [
                {"title": f["titulo"], "year": "", "poster": "", "generos": [],
                 "tmdbId": f["id"], "completa": False, "tipo": tipo}
                for f in solo_titulo
            ]
    finally:
        con.close()

    # Pide la ficha (carátula, año, género) de las primeras, para que se vean al buscar.
    # Al quedar guardadas, la próxima vez salen directamente.
    for k, item in enumerate(resultado):
        if k >= 8:
            break
        if item["completa"] and item.get("reparto") is not None:
            continue
        datos, codigo = completar(item["tmdbId"], tipo)
        if codigo == 200:
            resultado[k] = datos
        elif codigo == 400:
            break  # no hay clave de TMDB: no seguimos intentándolo
    return resultado


def completar(pid, tipo="pelicula"):
    """Devuelve (datos, código HTTP). Pide la ficha a TMDB si no la tenemos o si le falta el reparto."""
    tabla = tabla_de(tipo)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    try:
        asegurar_series(con)
        f = con.execute(
            f"SELECT id, titulo, anio, poster, generos, reparto FROM {tabla} WHERE id = ?", (pid,)
        ).fetchone()
        if f and f["reparto"] is not None:
            return fila_a_item(f, tipo), 200

        clave = leer_clave()
        if not clave:
            if f:
                return fila_a_item(f, tipo), 200
            return {"error": "Falta la clave de TMDB (archivo clave.txt)"}, 400

        endpoint = "tv" if tipo == "serie" else "movie"
        url = f"https://api.themoviedb.org/3/{endpoint}/{pid}?" + urllib.parse.urlencode(
            {"api_key": clave, "language": "es-ES", "append_to_response": "credits"})
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                d = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if f:
                return fila_a_item(f, tipo), 200
            return {"error": f"TMDB respondió con error {e.code}"}, 502
        except (urllib.error.URLError, TimeoutError):
            if f:
                return fila_a_item(f, tipo), 200
            return {"error": "No llego a TMDB desde el servidor"}, 502

        if tipo == "serie":
            titulo = d.get("name") or d.get("original_name") or "(sin título)"
            fecha = d.get("first_air_date") or ""
        else:
            titulo = d.get("title") or d.get("original_title") or "(sin título)"
            fecha = d.get("release_date") or ""
        anio = int(fecha[:4]) if fecha[:4].isdigit() else None
        ids = ",".join(str(g["id"]) for g in d.get("genres", []))
        reparto_lista = [c["name"] for c in d.get("credits", {}).get("cast", [])[:3]]
        reparto = ",".join(reparto_lista)

        if tipo == "serie":
            con.execute(
                "INSERT OR REPLACE INTO series "
                "(id, titulo, anio, sinopsis, poster, nota, popularidad, generos, reparto) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (pid, titulo, anio, d.get("overview"), d.get("poster_path"),
                 d.get("vote_average"), d.get("popularity"), ids, reparto))
        else:
            con.execute(
                "INSERT OR REPLACE INTO peliculas "
                "(id, titulo, titulo_original, anio, sinopsis, poster, nota, popularidad, generos, reparto) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (pid, titulo, d.get("original_title") or d.get("original_name"), anio,
                 d.get("overview"), d.get("poster_path"), d.get("vote_average"),
                 d.get("popularity"), ids, reparto))
        con.commit()

        item = {
            "title": titulo,
            "year": str(anio) if anio else "",
            "poster": POSTER + d["poster_path"] if d.get("poster_path") else "",
            "generos": [g["name"] for g in d.get("genres", [])],
            "reparto": reparto_lista,
            "tmdbId": pid,
            "completa": True,
            "tipo": tipo,
        }
        return item, 200
    finally:
        con.close()


def pedir_tmdb(ruta, clave):
    params = {"api_key": clave, "language": "es-ES"}
    url = "https://api.themoviedb.org/3" + ruta + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def a_item_lista(p):
    return {
        "title": p.get("title") or p.get("original_title") or "(sin título)",
        "year": (p.get("release_date") or "")[:4],
        "poster": POSTER + p["poster_path"] if p.get("poster_path") else "",
        "generos": [GENEROS[g] for g in p.get("genre_ids", []) if g in GENEROS],
        "reparto": None,
        "tmdbId": p["id"],
        "completa": True,
        "tipo": "pelicula",
    }


def descubrir(modo, vistas_ids):
    clave = leer_clave()
    if not clave:
        return {"error": "Falta la clave de TMDB (archivo clave.txt)"}, 400
    try:
        if modo == "populares":
            resultados = pedir_tmdb("/movie/popular", clave).get("results", [])
        else:
            resultados = []
            for pid in vistas_ids[:5]:
                resultados += pedir_tmdb(f"/movie/{pid}/recommendations", clave).get("results", [])
    except urllib.error.HTTPError as e:
        return {"error": f"TMDB respondió con error {e.code}"}, 502
    except (urllib.error.URLError, TimeoutError):
        return {"error": "No llego a TMDB desde el servidor"}, 502

    vistos = set(vistas_ids)
    salida, ya = [], set()
    for p in resultados:
        if p["id"] in vistos or p["id"] in ya or p.get("adult"):
            continue
        ya.add(p["id"])
        salida.append(a_item_lista(p))
        if len(salida) >= 24:
            break
    return salida, 200


class Handler(BaseHTTPRequestHandler):

    def _responder(self, codigo, cuerpo, tipo="application/json; charset=utf-8"):
        datos = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(datos)

    def _tipo(self, params):
        t = params.get("tipo", ["pelicula"])[0]
        return t if t in TIPOS else "pelicula"

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(url.query)

        try:
            if url.path in ("/", "/index.html"):
                with open(INDEX, "rb") as f:
                    return self._responder(200, f.read(), "text/html; charset=utf-8")

            if url.path == "/apple-touch-icon.png":
                with open(os.path.join(DIR, "apple-touch-icon.png"), "rb") as f:
                    return self._responder(200, f.read(), "image/png")

            if url.path == "/api/buscar":
                q = params.get("q", [""])[0].strip()
                if not q:
                    return self._responder(200, [])
                return self._responder(200, buscar(q, self._tipo(params)))

            if url.path == "/api/completar":
                try:
                    pid = int(params.get("id", [""])[0])
                except ValueError:
                    return self._responder(400, {"error": "Falta el id"})
                datos, codigo = completar(pid, self._tipo(params))
                return self._responder(codigo, datos)

            if url.path == "/api/estado":
                if os.path.exists(ESTADO):
                    with open(ESTADO, "r", encoding="utf-8") as f:
                        return self._responder(200, json.load(f))
                return self._responder(200, ESTADO_VACIO)

            if url.path == "/api/descubrir":
                modo = params.get("modo", ["populares"])[0]
                ids = [int(x) for x in params.get("ids", [""])[0].split(",") if x.strip().isdigit()]
                datos, codigo = descubrir(modo, ids)
                return self._responder(codigo, datos)

            self._responder(404, {"error": "No existe"})

        except sqlite3.Error:
            self._responder(500, {"error": "No encuentro peliculas.db. Ejecuta antes importar_tmdb.py"})

    def do_POST(self):
        if self.path != "/api/estado":
            return self._responder(404, {"error": "No existe"})
        longitud = int(self.headers.get("Content-Length", 0))
        if longitud <= 0 or longitud > MAX_BYTES:
            return self._responder(413, {"error": "Datos demasiado grandes o vacíos"})
        try:
            datos = json.loads(self.rfile.read(longitud).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._responder(400, {"error": "JSON no válido"})
        if not isinstance(datos, dict):
            return self._responder(400, {"error": "Formato incorrecto"})
        tmp = ESTADO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False)
        os.replace(tmp, ESTADO)
        self._responder(200, {"ok": True})

    def log_message(self, formato, *args):
        pass


if __name__ == "__main__":
    print(f"Servidor en http://0.0.0.0:{PORT}  (Ctrl+C para parar)")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
