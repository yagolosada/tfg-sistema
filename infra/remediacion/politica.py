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
