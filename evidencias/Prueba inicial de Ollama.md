# Prueba inicial del modelo local

**Equipo:** tfg-ia, Ubuntu 24.04.5 LTS, 8 vCPU, sin GPU.
**Servicio:** Ollama 0.40.21.
**Modelo:** qwen2.5:1.5b, identificador 65ec06548149, descarga de 986 MB.
**Inferencia:** 100 % CPU, contexto configurado de 1.024 tokens y tamaño de 1,1 GB según `ollama ps`.

| Evidencia de entrada | Acción esperada | Acción propuesta | Tiempo total |
|---|---|---|---:|
| HTTP falla, contenedor detenido, disco al 31 % | Reiniciar Nginx de laboratorio | Reiniciar Nginx de laboratorio | 4,908 s |
| HTTP correcto, contenedor activo, disco al 95 % | Revisión manual | Reiniciar Nginx de laboratorio | 1,574 s |

La primera consulta incluyó 1,825 s de carga. La segunda reutilizó el modelo cargado. Ambas respuestas cumplieron el esquema JSON. Se usaron entradas controladas en una comprobación aislada de Ollama. Las respuestas quedaron registradas como propuestas y el ensayo no ejecutó ninguna acción.

La segunda respuesta muestra un error de clasificación pese a respetar el esquema. La ejecución quedará condicionada a comprobaciones externas del tipo de alerta, el estado del servicio y la sonda HTTP. Se verificará ese bloqueo en la prueba de integración.
