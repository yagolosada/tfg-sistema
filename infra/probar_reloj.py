"""Prueba acotada del reloj real de la VM de operaciones y de su efecto en TLS."""

import argparse
import datetime
import json
import os
import socket
import ssl
import subprocess
import sys
import time
from functools import partial
from pathlib import Path
from urllib.request import Request, urlopen

HOST_HTTPS = "grafana.com"
URL_HTTPS = f"https://{HOST_HTTPS}/"


def comando(*args):
    return subprocess.run(args, text=True, capture_output=True, check=True, timeout=15).stdout


def comprobar_https():
    respuesta = subprocess.run(
        [
            "curl", "--silent", "--show-error", "--max-time", "8",
            "--output", "/dev/null", "--write-out", "%{http_code}", URL_HTTPS,
        ],
        capture_output=True,
        text=True,
        timeout=10,
        env={**os.environ, "LC_ALL": "C"},
    )
    return {
        "curl": respuesta.returncode,
        "http": respuesta.stdout.strip(),
        "error": respuesta.stderr.strip(),
    }


def inicio_certificado():
    contexto = ssl.create_default_context()
    with socket.create_connection((HOST_HTTPS, 443), timeout=5) as conexion:
        with contexto.wrap_socket(conexion, server_hostname=HOST_HTTPS) as tls:
            return ssl.cert_time_to_seconds(tls.getpeercert()["notBefore"])


def momento_utc(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).isoformat()


def restaurar(epoch, monotonic, ntp):
    esperado = epoch + time.monotonic() - monotonic
    time.clock_settime(time.CLOCK_REALTIME, esperado)
    if ntp:
        comando("timedatectl", "set-ntp", "true")
    if abs(time.time() - esperado) > 5:
        raise RuntimeError("La hora restaurada se desvia de la referencia")


def consultar_modelo(ollama, evidencia):
    acciones = ["restaurar_hora_laboratorio", "revision_manual"]
    datos = {
        "model": "qwen2.5:1.5b",
        "stream": False,
        "format": {
            "type": "object",
            "properties": {
                "diagnostico": {"type": "string"},
                "accion": {"type": "string", "enum": acciones},
            },
            "required": ["diagnostico", "accion"],
            "additionalProperties": False,
        },
        "options": {"temperature": 0, "num_ctx": 1024, "num_predict": 120},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Diagnostica el fallo TLS en una VM de laboratorio. Si el mismo HTTPS "
                    "funcionaba antes, el codigo curl es 60 y la hora local se ha desplazado "
                    "por detras del inicio de validez del certificado, elige "
                    "restaurar_hora_laboratorio. En otro caso elige revision_manual. "
                    "Explica la causa con una frase corta en espanol."
                ),
            },
            {"role": "user", "content": json.dumps(evidencia)},
        ],
    }
    peticion = Request(
        ollama.rstrip("/") + "/api/chat",
        json.dumps(datos).encode(),
        {"Content-Type": "application/json"},
    )
    with urlopen(peticion, timeout=20) as respuesta:
        registro = json.load(respuesta)
    propuesta = json.loads(registro["message"]["content"])
    return {
        "diagnostico": propuesta["diagnostico"],
        "accion": propuesta["accion"],
        "ollama_s": round(registro["total_duration"] / 1e9, 3),
    }


def aplicar_correccion(propuesta, fallo, hora, inicio_validez, corregir):
    """Ejecuta solo la accion elegida para un certificado aun no valido."""
    permitida = (
        propuesta.get("accion") == "restaurar_hora_laboratorio"
        and fallo["curl"] == 60
        and "certificate is not yet valid" in fallo["error"]
        and hora < inicio_validez
    )
    if permitida:
        corregir()
    return permitida


def ejecutar(ollama):
    if socket.gethostname().split(".")[0] != "tfg-sistema":
        raise RuntimeError("Esta prueba solo puede ejecutarse en tfg-sistema")
    ntp = comando("timedatectl", "show", "-p", "NTP", "--value").strip() == "yes"
    sincronizado = comando("timedatectl", "show", "-p", "NTPSynchronized", "--value").strip()
    if not ntp or sincronizado != "yes":
        raise RuntimeError("La VM debe tener NTP activo y sincronizado al iniciar")
    control = comprobar_https()
    if control["curl"] != 0 or control["http"] != "200":
        raise RuntimeError(f"No se pudo validar el control HTTPS: {control}")
    certificado = inicio_certificado()
    with urlopen(ollama.rstrip("/") + "/api/version", timeout=4) as ver:
        json.load(ver)
    original, monotonic = time.time(), time.monotonic()
    desplazada = certificado - 300
    temporizador = f"tfg-reloj-rescate-{os.getpid()}"
    comando(
        "systemd-run", "--quiet", f"--unit={temporizador}", "--on-active=80s",
        "--timer-property=AccuracySec=1s", sys.executable, str(Path(__file__).resolve()),
        "--rescate", str(original), str(monotonic), "1",
    )
    propuesta = None
    accion_aprobada = False
    corregir = partial(restaurar, original, monotonic, ntp)
    try:
        comando("timedatectl", "set-ntp", "false")
        time.clock_settime(time.CLOCK_REALTIME, desplazada)
        fallo = comprobar_https()
        evidencia = {
            "servidor": socket.gethostname(),
            "control_https": control,
            "https_con_reloj_alterado": fallo,
            "hora_original_utc": momento_utc(original),
            "hora_alterada_utc": momento_utc(time.time()),
            "certificado_valido_desde_utc": momento_utc(certificado),
            "desfase_s": round(time.time() - original),
        }
        print(json.dumps(evidencia, ensure_ascii=False), flush=True)
        try:
            propuesta = consultar_modelo(ollama, evidencia)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            propuesta = {"accion": "revision_manual", "error": type(exc).__name__}
        accion_aprobada = aplicar_correccion(
            propuesta, fallo, time.time(), certificado, corregir
        )
    finally:
        if not accion_aprobada:
            corregir()
        comando("systemctl", "stop", f"{temporizador}.timer")
    verificacion = comprobar_https()
    print(
        json.dumps(
            {
                "propuesta": propuesta,
                "accion_aprobada": accion_aprobada,
                "restauracion": "accion_autorizada" if accion_aprobada else "rescate",
                "hora_restaurada_utc": momento_utc(time.time()),
                "https_restaurado": verificacion,
                "ntp": comando("timedatectl", "show", "-p", "NTP", "--value").strip(),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    if verificacion["curl"] != 0 or verificacion["http"] != "200" or not accion_aprobada:
        raise RuntimeError("La prueba no confirmo la remediacion completa")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama", default="http://192.168.1.51:11434")
    parser.add_argument("--rescate", nargs=3)
    args = parser.parse_args()
    if args.rescate:
        epoch, inicio, estaba_activo = args.rescate
        restaurar(float(epoch), float(inicio), estaba_activo == "1")
    else:
        ejecutar(args.ollama)
