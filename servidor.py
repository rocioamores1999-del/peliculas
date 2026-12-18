#!/usr/bin/env python3
"""
Servidor sencillo para la app de películas (Fase 4).

- Sirve index.html en http://IP_DEL_CONTENEDOR:8080
- /api/buscar?q=texto  busca en la base de datos peliculas.db
- /api/estado          GET lee tus listas, POST las guarda en estado.json

Solo usa la biblioteca estándar de Python: no hay que instalar nada.
"""
import json
import os
import sqlite3
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(DIR, "peliculas.db")
ESTADO = os.path.join(DIR, "estado.json")
INDEX = os.path.join(DIR, "index.html")
PORT = 8080
MAX_BYTES = 5_000_000  # tope de tamaño para lo que se guarda

GENEROS = {
    28: "Acción", 12: "Aventura", 16: "Animación", 35: "Comedia", 80: "Crimen",
    99: "Documental", 18: "Drama", 10751: "Familiar", 14: "Fantasía", 36: "Historia",
    27: "Terror", 10402: "Música", 9648: "Misterio", 10749: "Romance",
    878: "Ciencia ficción", 53: "Suspense", 10752: "Bélica", 37: "Western",
}

ESTADO_VACIO = {"items": [], "torneos": [], "juego": None}


def pelicula_desde_fila(f):
    ids = (f["generos"] or "").split(",")
    generos = [GENEROS[int(x)] for x in ids if x.strip().isdigit() and int(x) in GENEROS]
    poster = "https://image.tmdb.org/t/p/w342" + f["poster"] if f["poster"] else ""
    return {
        "title": f["titulo"],
        "year": str(f["anio"]) if f["anio"] else "",
        "poster": poster,
        "generos": generos,
        "tmdbId": f["id"],
    }


class Handler(BaseHTTPRequestHandler):

    def _responder(self, codigo, cuerpo, tipo="application/json; charset=utf-8"):
        datos = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(datos)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)

        if url.path in ("/", "/index.html"):
            with open(INDEX, "rb") as f:
                return self._responder(200, f.read(), "text/html; charset=utf-8")

        if url.path == "/api/buscar":
            q = urllib.parse.parse_qs(url.query).get("q", [""])[0].strip()
            if not q:
                return self._responder(200, [])
            try:
                con = sqlite3.connect(DB)
                con.row_factory = sqlite3.Row
                filas = con.execute(
                    "SELECT id, titulo, anio, poster, generos FROM peliculas "
                    "WHERE titulo LIKE ? ORDER BY popularidad DESC LIMIT 20",
                    (f"%{q}%",),
                ).fetchall()
                con.close()
            except sqlite3.Error:
                return self._responder(500, {"error": "No encuentro peliculas.db. Ejecuta antes importar_tmdb.py"})
            return self._responder(200, [pelicula_desde_fila(f) for f in filas])

        if url.path == "/api/estado":
            if os.path.exists(ESTADO):
                with open(ESTADO, "r", encoding="utf-8") as f:
                    return self._responder(200, json.load(f))
            return self._responder(200, ESTADO_VACIO)

        self._responder(404, {"error": "No existe"})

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
        os.replace(tmp, ESTADO)  # guarda de forma segura: primero un temporal, luego el definitivo
        self._responder(200, {"ok": True})

    def log_message(self, formato, *args):
        pass  # no llenar la consola de avisos


if __name__ == "__main__":
    print(f"Servidor en http://0.0.0.0:{PORT}  (Ctrl+C para parar)")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
