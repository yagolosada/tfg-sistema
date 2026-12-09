# Plan de implementación del proyecto ASIR

**Objetivo.** Detectar fallos de un servicio de laboratorio, clasificarlos con un modelo local y verificar la recuperación después de una acción autorizada.

**Arquitectura.** tfg-ia ejecuta Ollama en CPU. tfg-sistema ejecuta Grafana, Prometheus, Keep, un servicio Nginx de laboratorio y un ejecutor restringido. Grafana evalúa las sondas periódicamente y Keep procesa las alertas. La verificación comprueba el estado HTTP tras la intervención.

**Tecnologías.** Ubuntu 24.04 LTS, Ollama, Qwen2.5 1.5B, Docker Compose, Grafana OSS, Prometheus, Blackbox Exporter, Keep y Nginx.

## Implementación y pruebas

- [ ] Instalar Ollama y comprobar respuesta local en CPU con un esquema JSON. Registrar versión, latencia y RAM. Conectar los servidores mediante canal privado.
- [ ] Versionar el despliegue en infra/compose.yaml, el aprovisionamiento de Grafana en infra/grafana/ y la configuración de Prometheus en infra/prometheus/. Verificar reinicio conservando estado.
- [ ] Guardar el flujo en infra/keep/. Enviar alerta real desde Grafana y comprobar recepción del estado de recuperación.
- [ ] Implementar el ejecutor local con acciones enumeradas. Limitar a Nginx de laboratorio y comprobar servicio y sonda antes y después. Probar respuesta inválida, alertas duplicadas, servicio ya sano, modelo indisponible y fallo persistente.
- [ ] Medir detección, inferencia y recuperación. Comparar decisiones con una regla fija. Guardar pruebas y capturas reales en evidencias/.
- [ ] Redactar README de instalación y uso. Mantener historial de commits locales. Publicación de GitHub al final.
- [ ] Rellenar plantilla Word del centro. Cerrar índice, paginación, citas, coste en euros, capturas, resultados y conclusiones con datos verificados.
- [ ] Preparar PowerPoint de seis diapositivas con texto hablado en todas las notas del ponente. Presupuesto de diez minutos, cuatro de explicación, cinco de demo y uno de cierre. Cinco minutos adicionales para preguntas.
- [ ] Grabar y verificar vídeo de la demostración. Revisar todos los puntos de la guía antes de publicar.
