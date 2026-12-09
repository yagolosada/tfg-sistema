"""Ciclo de incidentes de Keep asociado a episodios del laboratorio."""

import json
import sqlite3
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5


SERVICIOS = {
    "nginx_demo_http": ("Nginx de laboratorio", "critical"),
    "api_dependencia": ("API de laboratorio", "warning"),
    "disco_alto": ("Espacio en disco", "warning"),
}
ABIERTOS = {"firing", "acknowledged"}


class ErrorKeep(RuntimeError):
    """Keep no pudo registrar o actualizar el incidente."""


class IncidentesKeep:
    def __init__(self, base: Path, url: str = "http://127.0.0.1:8080"):
        self.base = base
        self.url = url.rstrip("/")
        with closing(sqlite3.connect(base)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS resultados_incidentes "
                "(id TEXT PRIMARY KEY, resultado TEXT NOT NULL, publicado INTEGER DEFAULT 0)"
            )

    def peticion(self, metodo, ruta, datos=None):
        body = json.dumps(datos).encode("utf-8") if datos is not None else None
        req = Request(
            self.url + ruta,
            data=body,
            method=metodo,
            headers={
                "Authorization": "Bearer laboratorio-local",
                "Content-Type": "application/json",
            },
        )
        try:
            with urlopen(req, timeout=5) as respuesta:
                contenido = respuesta.read()
            return json.loads(contenido) if contenido else None
        except HTTPError as exc:
            if metodo == "GET" and exc.code == 404:
                return None
            raise ErrorKeep(f"Keep devolvió HTTP {exc.code} en {metodo} {ruta}") from exc
        except (OSError, HTTPException, ValueError) as exc:
            raise ErrorKeep(f"Keep no respondió a {metodo} {ruta}") from exc

    def abrir(self, tipo, huella, inicio):
        # La identidad se conserva al repetir la entrega o reiniciar el ejecutor.
        identificador = str(uuid5(NAMESPACE_URL, f"tfg-asir/incidentes/{huella}/{inicio}"))
        ruta = f"/incidents/{identificador}"
        incidente = self.peticion("GET", ruta)
        if incidente is None:
            servicio, gravedad = SERVICIOS[tipo]
            incidente = self.peticion(
                "POST",
                "/incidents",
                {
                    "id": identificador,
                    "user_generated_name": f"TFG · {servicio}",
                    "user_summary": "Alerta recibida. Diagnóstico y comprobación en curso.",
                    "severity": gravedad,
                    # El estado de la alerta por sí solo no cierra un incidente.
                    "resolve_on": "never",
                },
            )
        if (
            not isinstance(incidente, dict)
            or incidente.get("id") != identificador
            or incidente.get("resolve_on") != "never"
            or "status" not in incidente
        ):
            raise ErrorKeep("Keep no confirmó la identidad y la política del incidente")
        if not incidente.get("alerts_count"):
            self.peticion("POST", ruta + "/alerts", [huella])
        return incidente

    def resultado(self, identificador):
        with closing(sqlite3.connect(self.base)) as db:
            registro = db.execute(
                "SELECT resultado FROM resultados_incidentes WHERE id = ?", (identificador,)
            ).fetchone()
        return json.loads(registro[0]) if registro else None

    def conservar(self, identificador, resultado):
        with closing(sqlite3.connect(self.base)) as db:
            db.execute(
                "INSERT INTO resultados_incidentes (id, resultado) VALUES (?, ?)",
                (identificador, json.dumps(resultado, ensure_ascii=False)),
            )
            db.commit()

    def publicar(self, incidente, resultado, nota):
        identificador = incidente["id"]
        estado = incidente["status"]
        ruta = f"/incidents/{identificador}"
        with closing(sqlite3.connect(self.base)) as db:
            (publicado,) = db.execute(
                "SELECT publicado FROM resultados_incidentes WHERE id = ?", (identificador,)
            ).fetchone()

        if publicado:
            return estado

        if estado in ABIERTOS:
            recuperado = (
                resultado["resultado"] == "recuperado"
                and resultado.get("accion_ejecutada") in {
                    "reiniciar_nginx_demo", "restaurar_proxy_api"
                }
                and resultado.get("verificacion") == "HTTP 200"
            )
            self.peticion("PUT", ruta, {"user_summary": nota})
            if recuperado:
                cerrado = self.peticion("POST", ruta + "/status", {"status": "resolved"})
                if not isinstance(cerrado, dict) or cerrado.get("status") != "resolved":
                    raise ErrorKeep("Keep no confirmó el cierre del incidente")
                estado = cerrado["status"]

        with closing(sqlite3.connect(self.base)) as db:
            db.execute(
                "UPDATE resultados_incidentes SET publicado = 1 WHERE id = ?", (identificador,)
            )
            db.commit()
        return estado
