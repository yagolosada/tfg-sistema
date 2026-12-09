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

## Seguimiento de incidentes en Keep

| Episodio | Identificador de Keep | Resultado observado |
| --- | --- | --- |
| Nueva caída de Nginx | `41f4e549-e8ed-5335-a68f-fba16bdd861f` | El flujo abrió un incidente con una alerta vinculada. Inició Nginx, comprobó HTTP 200 y cambió el incidente a `resolved`. [Ficha del incidente cerrado](capturas/keep-incidente-auto.png). |
| Rechazo de credencial de la API | `4ce4ee3a-1274-5cfa-8fd1-ef0ea7efa01b` | Con salud y dependencia en 200 y datos en 401, el flujo registró el diagnóstico y la intervención solicitada. El incidente quedó en `firing` con una alerta vinculada. [Ficha del incidente abierto](capturas/keep-incidente-manual.png). |

Ambos incidentes registraron `resolve_on: never`. El estado de la alerta y el del incidente se administran por separado. Las pruebas unitarias del adaptador también verifican que un aviso de recuperación de la sonda conserva abierto un incidente derivado, que cada episodio nuevo recibe su propia ficha y que se puede repetir la publicación sin repetir una corrección.
