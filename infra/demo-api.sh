#!/bin/sh
set -eu

base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$base"
marca="$base/api/estado/degradada"
override="$base/api/estado/upstream.inc"

recargar_api() {
    sudo docker compose exec -T api-demo nginx -t
    sudo docker compose exec -T api-demo nginx -s reload
}

case ${1:-estado} in
    fallo) touch "$marca" ;;
    restaurar) rm -f -- "$marca" ;;
    ruta-incorrecta)
        temporal=$(mktemp "$base/api/estado/.upstream.XXXXXX")
        trap 'rm -f -- "$temporal"' EXIT
        printf '%s\n' 'set $tfg_upstream http://api-dependencia:80/estado-inexistente;' > "$temporal"
        chmod 644 "$temporal"
        mv -f -- "$temporal" "$override"
        if ! recargar_api; then
            rm -f -- "$override"
            recargar_api
            exit 1
        fi
        ;;
    restaurar-ruta)
        rm -f -- "$override"
        recargar_api
        ;;
    revocar-acceso) sh credenciales-api.sh revocar ;;
    sincronizar-acceso)
        sh credenciales-api.sh sincronizar
        # La recarga es gradual. Comprueba el nuevo trabajador antes de mostrar el estado.
        for espera in 1 2 3 4 5; do
            if curl -fs --max-time 2 -o /dev/null http://127.0.0.1:8089/api/v1/datos; then
                break
            fi
            sleep 1
        done
        ;;
    estado) ;;
    *) printf 'Uso: sh demo-api.sh [estado|fallo|restaurar|ruta-incorrecta|restaurar-ruta|revocar-acceso|sincronizar-acceso]\n' >&2; exit 2 ;;
esac
for ruta in salud datos; do
    printf '\n/api/v1/%s\n' "$ruta"
    curl -sS --max-time 4 -w '\nHTTP %{http_code}\n' "http://127.0.0.1:8089/api/v1/$ruta"
done
printf '\nDependencia directa\n'
curl -sS --max-time 4 -w '\nHTTP %{http_code}\n' "http://127.0.0.1:8090/salud"
