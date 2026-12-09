"""Endpoint privado para evaluar alertas y recuperar el servicio de laboratorio."""

import hmac
import json
import logging
import os
import re
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from tempfile import TemporaryDirectory
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .incidentes import ErrorKeep, IncidentesKeep
from .politica import autorizar_reinicio, autorizar_restauracion_proxy

MODELO = "qwen2.5:1.5b"
SCHEMA = {
    "type": "object",
    "properties": {
        "diagnostico": {"type": "string"},
        "accion": {
            "type": "string",
            "enum": ["reiniciar_nginx_demo", "restaurar_proxy_api", "revision_manual"],
        },
    },
    "required": ["diagnostico", "accion"],
    "additionalProperties": False,
}
PATRON_HUELLA = re.compile(r"[a-zA-Z0-9_-]{1,128}")
PATRON_FECHA = re.compile(r"[0-9TZt .:+-]{10,64}")


class Remediador:
    def __init__(self, base: Path, incidentes: IncidentesKeep | None = None):
        self.base = base
        self.lock = threading.Lock()
        self.incidentes = incidentes
        with closing(sqlite3.connect(self.base)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS intentos "
                "(huella TEXT, inicio TEXT, PRIMARY KEY (huella, inicio))"
            )

    def procesar(self, alerta: dict) -> dict:
        if not isinstance(alerta, dict):
            raise ValueError("Se requiere una alerta JSON")
        tipo, estado, huella, inicio = (
            alerta.get(campo) for campo in ("tipo", "estado", "huella", "inicio")
        )
        if tipo not in ("nginx_demo_http", "disco_alto", "api_dependencia") or estado not in (
            "firing",
            "resolved",
        ):
            raise ValueError("Tipo o estado de alerta no admitido")
        if not isinstance(huella, str) or not PATRON_HUELLA.fullmatch(huella):
            raise ValueError("Huella de alerta no valida")
        if estado == "resolved":
            return {"resultado": "cerrado"}
        if not isinstance(inicio, str) or not PATRON_FECHA.fullmatch(inicio):
            raise ValueError("Inicio de episodio no valido")

        with self.lock:
            if self.incidentes is None:
                return self.evaluar(tipo, estado, huella, inicio)
            incidente = self.incidentes.abrir(tipo, huella, inicio)
            identificador = incidente["id"]
            resultado = self.incidentes.resultado(identificador)
            if resultado is None:
                resultado = self.evaluar(tipo, estado, huella, inicio)
                self.incidentes.conservar(identificador, resultado)
            estado_incidente = self.incidentes.publicar(
                incidente, resultado, nota_operativa(resultado)
            )
            return dict(
                resultado, incidente_id=identificador, estado_incidente=estado_incidente
            )

    def evaluar(self, tipo, estado, huella, inicio):
        with closing(sqlite3.connect(self.base)) as db:
            ya_intentado = db.execute(
                "SELECT 1 FROM intentos WHERE huella = ? AND inicio = ?",
                (huella, inicio),
            ).fetchone()
        if ya_intentado:
            return {"resultado": "duplicado"}

        evidencia = {"tipo": tipo}
        if tipo == "api_dependencia":
            evidencia["api_salud_http"] = self.estado_http("http://127.0.0.1:8089/api/v1/salud")
            evidencia["api_datos_http"] = self.estado_http("http://127.0.0.1:8089/api/v1/datos")
            evidencia["dependencia_http"] = self.estado_http("http://127.0.0.1:8090/salud")
            referencia, actual = self.upstreams()
            evidencia.update(
                destino_referencia=referencia,
                destino_activo=actual,
                configuracion_cambiada=referencia != actual if referencia and actual else None,
            )
            http, activo = None, None
        else:
            http, activo = self.http_operativo(), self.nginx_activo()
            evidencia.update(http_200=http, nginx_activo=activo)
        revision = {"resultado": "revision_manual", "motivo": "sin_correccion_autorizada_para_la_evidencia"}
        if (
            evidencia.get("api_salud_http") == 200
            and evidencia.get("api_datos_http") == 401
            and evidencia.get("dependencia_http") == 200
        ):
            revision.update(
                motivo="credencial_rechazada",
                siguiente_paso=(
                    "La dependencia responde, pero rechaza la credencial del proxy. "
                    "El operador debe comprobar la rotación y sincronizar la credencial autorizada."
                ),
            )
        try:
            diagnostico, accion, latencia = self.consultar_modelo(evidencia)
        except (OSError, HTTPException, ValueError, KeyError, TypeError):
            return {
                **revision,
                "estado_modelo": "no_disponible",
                "evidencia": evidencia,
            }

        resultado = {
            "diagnostico": diagnostico,
            "propuesta": accion,
            "ollama_s": latencia,
            "evidencia": evidencia,
        }
        reiniciar = autorizar_reinicio(tipo, estado, accion, http, activo)
        restaurar_proxy = autorizar_restauracion_proxy(estado, accion, evidencia)
        if not (reiniciar or restaurar_proxy):
            return dict(resultado, **revision)

        with closing(sqlite3.connect(self.base)) as db:
            db.execute("INSERT INTO intentos VALUES (?, ?)", (huella, inicio))
            db.commit()

        try:
            if restaurar_proxy:
                self.restaurar_proxy_api(evidencia["destino_activo"])
            else:
                self.iniciar_nginx()
        except (subprocess.SubprocessError, OSError) as exc:
            return dict(
                resultado,
                resultado="revision_manual",
                motivo=f"correccion_fallida:{type(exc).__name__}",
            )
        resultado["accion_ejecutada"] = accion
        for _ in range(8):
            recuperado = (
                self.estado_http("http://127.0.0.1:8089/api/v1/datos") == 200
                if restaurar_proxy else self.http_operativo() is True
            )
            if recuperado:
                return dict(resultado, resultado="recuperado", verificacion="HTTP 200")
            time.sleep(1)
        return dict(resultado, resultado="fallo_persistente", requiere_intervencion=True)

    @staticmethod
    def compose(*argumentos):
        p = subprocess.run(
            ["/usr/bin/docker", "compose", *argumentos],
            cwd=os.environ["TFG_COMPOSE_DIR"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return p.stdout

    def nginx_activo(self):
        try:
            salida = self.compose("ps", "--all", "--format", "json", "nginx-demo")
            estado = json.loads(salida)["State"]
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            return None
        if estado == "running":
            return True
        if estado == "exited":
            return False
        return None

    def http_operativo(self):
        return self.estado_http("http://127.0.0.1:8088/") == 200

    @staticmethod
    def estado_http(url):
        try:
            with urlopen(url, timeout=2) as respuesta:
                return respuesta.status
        except HTTPError as exc:
            return exc.code
        except (OSError, HTTPException):
            return 0

    @staticmethod
    def upstreams():
        estado = Path(os.environ["TFG_COMPOSE_DIR"]) / "api"

        def leer_destino(fichero):
            try:
                texto = fichero.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                return None
            coincidencia = re.fullmatch(r"\s*set \$tfg_upstream (https?://[^ ;]+);\s*", texto)
            return coincidencia.group(1) if coincidencia else None

        referencia = leer_destino(estado / "referencia.inc")
        override = estado / "estado" / "upstream.inc"
        return referencia, leer_destino(override) if override.exists() else referencia

    def iniciar_nginx(self):
        self.compose("start", "nginx-demo")

    def restaurar_proxy_api(self, destino_diagnosticado):
        referencia, actual = self.upstreams()
        if actual != destino_diagnosticado or referencia == actual:
            raise OSError("La configuracion cambio desde el diagnostico")

        override = Path(os.environ["TFG_COMPOSE_DIR"]) / "api" / "estado" / "upstream.inc"
        with TemporaryDirectory(prefix=".tfg-rollback-", dir=override.parent) as temporal:
            copia = Path(temporal) / override.name
            override.replace(copia)
            try:
                self.compose("exec", "-T", "api-demo", "nginx", "-t")
                self.compose("exec", "-T", "api-demo", "nginx", "-s", "reload")
            except (subprocess.SubprocessError, OSError):
                copia.replace(override)
                self.compose("exec", "-T", "api-demo", "nginx", "-s", "reload")
                raise

    @staticmethod
    def consultar_modelo(evidencia):
        sistema = (
            "Diagnostica una incidencia de laboratorio. Solo propone reiniciar_nginx_demo "
            "si tipo es nginx_demo_http y ambas comprobaciones son false. "
            "Para api_dependencia: si api_salud_http=200, api_datos_http=503, "
            "dependencia_http=200 y configuracion_cambiada=true, elige restaurar_proxy_api: "
            "el proxy cambio de ruta y la dependencia esta sana. "
            "Si dependencia_http=503 elige revision_manual: falla la propia dependencia. "
            "Para los demas casos elige revision_manual. Diagnostico breve en espanol."
        )
        schema = SCHEMA
        entrada = json.dumps(evidencia)
        if evidencia["tipo"] == "api_dependencia":
            schema = {
                **SCHEMA,
                "properties": {
                    **SCHEMA["properties"],
                    "accion": {"type": "string", "enum": ["restaurar_proxy_api", "revision_manual"]},
                },
            }
            sistema = (
                "Eres operador de una API de prueba. Devuelve una accion y un diagnostico "
                "de una frase en espanol. restaurar_proxy_api significa volver a la ruta "
                "de referencia del proxy Nginx. Si la ruta activa es distinta, la dependencia "
                "responde 200 y la API de datos responde 503, elige restaurar_proxy_api. "
                "Ejemplo: ruta distinta, dependencia 200, datos 503 => restaurar_proxy_api. "
                "Ejemplo: dependencia 503, datos 503 => revision_manual. "
                "Si datos responde 401 y salud y dependencia responden 200, la API no acepta "
                "la credencial del proxy. Elige revision_manual y pide sincronizar la credencial."
            )
            ruta = {
                True: "distinta de la configuracion validada",
                False: "igual a la configuracion validada",
                None: "sin verificar",
            }[evidencia["configuracion_cambiada"]]
            entrada = (
                f"Incidente actual: ruta del proxy {ruta}, "
                f"dependencia HTTP {evidencia['dependencia_http']}, "
                f"API datos HTTP {evidencia['api_datos_http']}, "
                f"API salud HTTP {evidencia['api_salud_http']}. Elige una accion."
            )
        body = {
            "model": MODELO,
            "stream": False,
            "format": schema,
            "options": {"temperature": 0, "num_ctx": 1024, "num_predict": 120},
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": entrada},
            ],
        }
        req = Request(
            os.environ["TFG_OLLAMA_URL"] + "/api/chat",
            json.dumps(body).encode(),
            {"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=16) as respuesta:
            registro = json.load(respuesta)
        salida = json.loads(registro["message"]["content"])
        diagnostico, accion = salida["diagnostico"], salida["accion"]
        if not isinstance(diagnostico, str) or not diagnostico.strip():
            raise ValueError("Diagnostico invalido")
        if accion not in schema["properties"]["accion"]["enum"]:
            raise ValueError("Accion invalida")
        return diagnostico[:400], accion, round(registro["total_duration"] / 1e9, 3)


def nota_operativa(resultado):
    """Resume el resultado comprobado para mostrarlo en la ficha de Keep."""
    if resultado.get("siguiente_paso"):
        return "Intervención del operador. " + resultado["siguiente_paso"]
    if resultado["resultado"] == "recuperado":
        accion = {
            "reiniciar_nginx_demo": "Se inició Nginx",
            "restaurar_proxy_api": "Se restauró la ruta de referencia",
        }[resultado["accion_ejecutada"]]
        return f"{accion}. Recuperación verificada con HTTP 200."
    if resultado["resultado"] == "duplicado":
        return "El episodio ya tiene un intento registrado. No se repite el cambio."
    return "Revisión manual. No se pudo confirmar una recuperación automática."


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    token = os.environ["TFG_REMEDIACION_TOKEN"]
    base = Path(os.environ["STATE_DIRECTORY"]) / "remediacion.sqlite"
    remediador = Remediador(base, incidentes=IncidentesKeep(base))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/healthz":
                self.responder(200, {"estado": "ok"})
            else:
                self.responder(404, {"error": "ruta_desconocida"})

        def do_POST(self):
            if self.path != "/evaluar":
                self.responder(404, {"error": "ruta_desconocida"})
                return
            if not hmac.compare_digest(
                self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()
            ):
                self.responder(401, {"error": "sin_autorizacion"})
                return
            try:
                longitud = int(self.headers.get("Content-Length", "0"))
                if not 0 < longitud <= 4096:
                    raise ValueError("Tamano de peticion no admitido")
                alerta = json.loads(self.rfile.read(longitud))
                resultado = remediador.procesar(alerta)
                resultado["nota_operativa"] = nota_operativa(resultado)
            except ErrorKeep as exc:
                logging.warning("%s", exc)
                self.responder(503, {"error": "incidente_keep_pendiente"})
                return
            except ValueError as exc:
                self.responder(400, {"error": str(exc)})
                return
            logging.info(
                json.dumps(
                    {"tipo": alerta["tipo"], "huella": alerta["huella"], **resultado},
                    ensure_ascii=False,
                )
            )
            self.responder(200, resultado)

        def setup(self):
            super().setup()
            self.connection.settimeout(8)

        def responder(self, estado, contenido):
            datos = json.dumps(contenido, ensure_ascii=False).encode("utf-8")
            self.send_response(estado)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

    ThreadingHTTPServer((os.environ["TFG_LISTEN"], 8079), Handler).serve_forever()


if __name__ == "__main__":
    main()
