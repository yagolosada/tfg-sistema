"""Decisión de autorización basada en la alerta y en comprobaciones locales."""


def autorizar_reinicio(
    tipo_alerta: str,
    estado_alerta: str,
    accion_modelo: str | None,
    http_operativo: bool | None,
    servicio_activo: bool | None,
) -> bool:
    """Permite iniciar Nginx de laboratorio solo ante una caída confirmada."""
    return (
        tipo_alerta == "nginx_demo_http"
        and estado_alerta == "firing"
        and accion_modelo == "reiniciar_nginx_demo"
        and http_operativo is False
        and servicio_activo is False
    )
 

def autorizar_restauracion_proxy(estado_alerta: str, accion_modelo: str, evidencia: dict) -> bool:
    """Autoriza volver a la ruta de referencia con la dependencia comprobada."""
    return (
        estado_alerta == "firing"
        and accion_modelo == "restaurar_proxy_api"
        and evidencia.get("tipo") == "api_dependencia"
        and evidencia.get("api_salud_http") == 200
        and evidencia.get("api_datos_http") == 503
        and evidencia.get("dependencia_http") == 200
        and evidencia.get("configuracion_cambiada") is True
        and evidencia.get("destino_referencia") == "http://api-dependencia:80/estado"
    )
