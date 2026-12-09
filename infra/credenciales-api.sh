#!/bin/sh
set -eu
umask 077

base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$base"
aceptada="$base/api/privado/dependencia/authorization.map"
enviada="$base/api/privado/proxy/authorization.inc"
mkdir -p "$(dirname "$aceptada")" "$(dirname "$enviada")"

mapa() {
    printf '"Bearer %s" 1;\n' "$1"
}

cabecera() {
    printf 'proxy_set_header Authorization "Bearer %s";\n' "$1"
}

leer_aceptada() {
    sed -n 's/^"Bearer \([0-9a-f]\{32\}\)" 1;$/\1/p' "$aceptada"
}

recargar() {
    sudo docker compose exec -T "$1" nginx -t &&
        sudo docker compose exec -T "$1" nginx -s reload
}

actualizar() {
    archivo=$1
    formato=$2
    token=$3
    servicio=$4
    temporal=$(mktemp "$(dirname "$archivo")/.actualizacion.XXXXXX")
    anterior=$(mktemp "$(dirname "$archivo")/.respaldo.XXXXXX")
    trap 'rm -f -- "$temporal" "$anterior"' EXIT
    cp -- "$archivo" "$anterior"
    "$formato" "$token" > "$temporal"
    mv -f -- "$temporal" "$archivo"
    if ! recargar "$servicio"; then
        mv -f -- "$anterior" "$archivo"
        recargar "$servicio" || true
        return 1
    fi
}

case ${1:-preparar} in
    preparar)
        if [ ! -f "$aceptada" ]; then
            mapa "$(openssl rand -hex 16)" > "$aceptada"
        fi
        if [ ! -f "$enviada" ]; then
            token=$(leer_aceptada)
            test -n "$token"
            cabecera "$token" > "$enviada"
        fi
        ;;
    revocar)
        actualizar "$aceptada" mapa "$(openssl rand -hex 16)" api-dependencia
        ;;
    sincronizar)
        token=$(leer_aceptada)
        test -n "$token"
        actualizar "$enviada" cabecera "$token" api-demo
        ;;
    *) printf 'Uso: sh credenciales-api.sh [preparar|revocar|sincronizar]\n' >&2; exit 2 ;;
esac
