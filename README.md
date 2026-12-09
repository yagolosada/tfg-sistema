# Monitorización y corrección de incidencias en Ubuntu con IA local

Arquitectura del sistema:

- Prometheus recolecta información mediante las peticiones Http de las sondas.

- Grafana realiza el análisis según unas reglas definidas.

- Keep activa el proceso de diagnóstico.

- Ejecutor: Abre un incidente en Keep. Asocia al incidente la alerta que lo ha generado. Consulta un modelo de lenguaje (IA) localmente (Ollama). Realiza la acción prevista cuando se cumplan determinadas condiciones. Vuelve a comprobar el servicio. Una vez se ha realizado correctamente la reparación del problema, se cierra automáticamente el incidente. Si hay alguna acción que deba realizar un Operador, permanece abierto mostrando el estado del diagnóstico y el paso a seguir.

Topología:



tfg-ia: 192.168.1.51 (8vCPU  y entre 4 y 8GB RAM) Ollama + Modelo qwen2.5:1.5b en modo CPU.

tfg-sistema: 192.168.1.52 (4vCPU y entre 4 y 8 GB RAM) Grafana, Prometheus, BlackBox Exporter, Keep, Nginx, API de prueba.



Versiones probadas: Ubuntu 24.04 LTS; Compose 2.40.3; Grafana 13.4.0; Prometheus 3.16.0; Blackbox Exporter 0.30.0; Nginx 1.30.8; Ollama 0.40.21.

Las imágenes se definen por digest en el archivo de compose. Durante el primer momento de carga de paquetes e imágenes, además del modelo del Ollama, se precisa conexión a internet.



## Instalación



Servidor de Inferencia (Modelo de Lenguaje).



Instalación del Ollama siguiendo su documentación para Linux. Descargamos el modelo antes de poner en marcha el aislamiento de redes.



### Servidor de operaciones



Instalamos Docker y las herramientas necesarias para los scripts utilizados. Copiamos todo el directorio infra en una ubicación estable en nuestra máquina. En este caso hemos utilizado ~/tfg-operaciones.

Configuración del Ollama:

sudo cp infra/systemd/ /etc/systemd/system/



```sh

ollama pull qwen2.5:1.5b

ollama list

```

En otra subred, modificamos el listen y la IP permitida para operaciones del Ollama. Debe ser la misma URL que pasaremos al instalador de operaciones. Para hacer esta prueba mantenemos el nombre de la VM tfg-sistema, por lo que sólo podemos testear en esta máquina.

### Servidor de operaciones

Instalación de Docker y herramientas necesarias para los scripts.

Copiamos el directorio infra completo a un lugar estable en nuestra máquina. En este caso vamos a utilizar ~/tfg-operaciones.



```sh

sudo install -d /etc/systemd/system/ollama.service.d

sudo install -m 0644 infra/ollama/10-laboratorio.conf /etc/systemd/system/ollama.service.d/

sudo systemctl daemon-reload



sudo systemctl restart ollama

systemctl is-active ollama

```

Con este instalador se creará el fichero .env y la clave de la API si no existiese. Espera a que esté disponible la API de Keep. Configura la comunicación con Grafana. Arranca todos los contenedores. El ejecutor está configurado como servicio systemd. Se importa el flujo en Keep. El inicializador del docker otorga los permisos adecuados al volumen de Keep. Al iniciar por primera vez se crean las bases de datos. Al arrancar, el ejecutor crea las tablas correspondientes a los intentos y resultados de los incidentes. La API devuelve un ejemplo de datos generado por sí misma.

Comprobación inicial:



```sh

sudo apt update

sudo apt install docker.io docker-compose-v2 curl openssl python3

sudo systemctl enable --now docker

cd ~/tfg-operaciones

curl -fsS http://192.168.1.51:11434/api/version

sh instalar-operaciones.sh http://192.168.1.51:11434

```

En Grafana, la query probe_success{job="nginx-http"} debe dar valor 1. Además, las rutas de salud, datos y dependencia deben devolver código 200 HTTP.

Acceso a Grafana y Keep:

Desde nuestro puesto de trabajo realizamos un tunnel hacia el laboratorio:

```sh

sudo docker compose ps

systemctl is-active tfg-remediacion

curl -fsS http://127.0.0.1:3001/api/health

curl -fsS http://127.0.0.1:8080/healthcheck

curl -fsS http://127.0.0.1:8088/

sh demo-api.sh estado

```

Grafana: http://localhost:3001. Usuario inicial admin. Contraseña obtenible en el fichero infra/.env dentro de la carpeta de copia de operaciones.

Keep: http://localhost:3000/incidents. Desde aquí podremos ver el estado del incidente, el resumen del diagnóstico y la alerta asociada. También tenemos acceso al feed donde se muestra el estado y timeline de cada alerta.

API de Keep y canal de notificación también están disponibles a través del tunel. Keep trabaja en modo laboratorio. No precisa de autenticación interactiva. Los accesos desde el host están ligados al localhost.

El ejecutor está escuchando en la red docker en el puerto 8079, requiere un token para acceder. Ollama está restringido al servidor de operaciones y sólo permite acceso local desde el puesto de administración.

Demostración funcional:

Desde la carpeta de operaciones ejecutamos los siguientes comandos.

Observamos el estado de los distintos servicios del laboratorio desde Grafana. Abrimos el nuevo incidente desde Keep (Incidents). Debemos esperar hasta que el servicio recupera su correcto funcionamiento. Si existe alguna acción manual abierta, deberemos cerrarla antes de generar un nuevo problema. A continuación se describe varios casos de prueba que pueden realizarse.

Caso Descripción Comando a ejecutar Resultado esperado

Ruta incorrecta sh demo-api.sh ruta-incorrecta Datos devuelven 503. Salud y dependencia siguen dando 200. El ejecutor corrige la ruta a su valor de referencia y comprueba que da respuesta 200. Cierra el incidente.

Credencial revocada sh demo-api.sh revocar-acceso Datos devuelven 401. Incidente abierto indicando que debe revisarse y sincronizarse la credencial. Operador ejecuta sh demo-api.sh sincronizar-acceso y comprueba que vuelve a dar 200. Cierra el incidente.

Nginx detenido sudo docker compose stop nginx-demo El ejecutor arranca el contenedor tras verificar su estado. Comprueba que da 200 y cierra el incidente.

Dependencia degradada sh demo-api.sh fallo Datos y dependencia devuelven 503. Incidente abierto. Para recuperarlo ejecutar sh demo-api.sh restaurar. Comprobar que da 200 y cerrar el incidente.

sh demo-api.sh estado Muestra los 3 códigos de respuesta HTTP. Si se ha cambiado manualmente la ruta, para revertirlo se puede ejecutar sh demo-api.sh restaurar-ruta. No se muestran las credenciales en este comando.

Si queremos cerrar manualmente una actuación, accedemos al incidente desde Keep (Incidents), pulsamos sobre el estado actual y seleccionamos Resolved tras confirmar que el servicio está correctamente restaurado. Puede darse el caso de que la alerta esté marcada como resuelta pero el incidente esté aún abierto.

Testeo del reloj y HTTPS:

Se puede realizar un test independiente con el siguiente comando:

sudo python3 probar_reloj.py

Para ello se necesita la VM tfg-sistema. Además, se necesita tener acceso a https://grafana.com/. También, debe estar activado el servicio NTP en el momento del arranque del sistema. Este script modifica temporalmente el tiempo real para simular un error en la validez del certificado TLS. El modelo puede decidir volver a la hora correcta. Se comprueba que el HTTPS devuelve 200 y se restaura el servicio NTP. Incluye la opción de restaurar desde un backup. Este test se realiza aparte de la demostración principal. Tras finalizar este test, se debe comprobar que el sistema mantiene la sincronización correcta. Reiniciamos Grafana y comprobamos que se vuelven a procesar las reglas de alerta.

```sh

ssh -N -L 3001:127.0.0.1:3001 -L 3000:127.0.0.1:3000 -L 8080:127.0.0.1:8080 -L 6001:127.0.0.1:6001 usuario@192.168.1.52

```

Persistencia y Diagnóstico:

- El estado se guarda en los volúmenes de Keep, Grafana, Prometheus y en el directorio de estado del ejecutor (unidad systemd). Antes de realizar un respaldo de las bases de datos SQLite de estas aplicaciones, habrá que coordinar dichas copias.

- La regla de alerta y su panel están definidos en ficheros. Si se modifica algún aspecto de ellos será necesario reiniciar grafana e ir comprobando el estado de las reglas.

- Si queremos identificar qué ejecución se produce, accederemos a la alerta asociada desde el incidente y correlacionaremos su log con el del ejecutor: sudo journalctl -u tfg-remediacion. El ejecutor utiliza la huella y el momento de inicio del incidente para poder reutilizar el mismo incidente ante nuevas entregas. Guarda el resultado en una base de datos SQLite para poder volver a publicar esa actuación sin tener que repetirla si fallase nuevamente.

- No incluir en el repositorio el fichero .env, la carpeta api/privado, ni la configuración del servicio que incluye tokens. Tampoco incluir los volúmenes. Esta solución de remediación habitual no tiene posibilidad de leer las credenciales de la API ni realizar su rotación. La unidad del ejecutor necesita del motor Docker para realizar las acciones fijas del laboratorio.

## Pruebas y documentación

```sh

timedatectl show -p NTP -p NTPSynchronized

sudo docker compose restart grafana

```

```sh

python3 -m unittest discover -s tests -v

```



En la carpeta evidencias encontramos los resultados observados y capturas de pantalla reales. En los materiales de entrega se diferencian la comprobación del proceso de autorización, pruebas de integración y vídeo de demostración. No incluye alta disponibilidad ni gestión de credenciales para entorno productivo.