# Resultados de integración del 9 de diciembre de 2026

| Prueba | Evidencia previa | Acción y resultado |
| --- | --- | --- |
| Nginx detenido, tres ejecuciones | Sonda HTTP fallida y contenedor detenido | Inicio automático y HTTP 200 en aproximadamente 30, 23 y 22 segundos |
| Dependencia degradada | Salud de la API 200, datos 503, dependencia directa 503, ruta sin cambios | Derivación a revisión. La recomendación inicial de reiniciar Nginx fue bloqueada |
| Cambio de ruta del proxy | Salud 200, datos 503, dependencia directa 200, ruta activa distinta de la referencia | Ollama seleccionó restaurar_proxy_api en 1,352 s. El ejecutor restauró la ruta, recargó Nginx y verificó HTTP 200 |
| Credencial del proxy revocada | Salud 200, datos 401, dependencia 200 y ruta sin cambios | Ollama eligió revisión manual. Keep pidió comprobar la rotación y sincronizar la credencial. La API volvió a 200 cuando el operador sincronizó la credencial |
| Reloj real de Operaciones alterado | HTTPS de control 200. Tras el cambio, curl 60 y certificado aún no válido | Ollama seleccionó restaurar_hora_laboratorio en 5,146 s. El ejecutor aplicó la acción. HTTPS volvió a 200 y NTP quedó sincronizado |

Los tiempos de recuperación de Nginx incluyen detección, notificación, inferencia y verificación. Son tres ensayos de laboratorio. La inferencia duró 1,244 s, 1,237 s y 1,225 s, respectivamente. La prueba del reloj se inicia como ensayo independiente y utiliza un respaldo que solo cubre la restauración de la VM si falla la secuencia principal. Tras el cambio de hora se reinició Grafana para restablecer su frecuencia de evaluación.

El recorrido de corrección de la ruta y el de intervención por credencial se grabaron en tiempo real. Las [capturas del panel](capturas/grafana-panel.png) y de la [nota de intervención en Keep](capturas/keep-intervencion.png) proceden del laboratorio desplegado. La credencial de ejemplo se generó localmente y su valor se mantuvo fuera de los registros.
