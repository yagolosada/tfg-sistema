#!/bin/sh
set -eu
umask 077

base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$base"

if [ ! -f .env ]; then
    printf 'KEEP_SECRET=%s\nGRAFANA_PASSWORD=%s\n' \
        "$(openssl rand -hex 32)" "$(openssl rand -hex 24)" > .env
fi

sh credenciales-api.sh preparar
sudo docker compose config --quiet
sudo docker compose up -d keep-backend keep-websocket-server

keep=http://127.0.0.1:8080
intento=0
until curl -fsS --max-time 2 "$keep/healthcheck" >/dev/null 2>&1; do
    intento=$((intento + 1))
    if [ "$intento" -ge 60 ]; then
        printf 'Keep no completó la inicialización de la API.\n' >&2
        exit 1
    fi
    sleep 2
done

if ! grep -q '^KEEP_GRAFANA_KEY=.' .env; then
    clave=$(curl -fsS -H 'Authorization: Bearer laboratorio-local' \
        -H 'Content-Type: application/json' \
        --data '{"name":"grafana-laboratorio","role":"webhook"}' \
        "$keep/settings/apikey" |
        python3 -c 'import json,sys; print(json.load(sys.stdin)["secret"])')
    printf 'KEEP_GRAFANA_KEY=%s\n' "$clave" >> .env
fi

sudo docker compose up -d
sh instalar-remediacion.sh "${1:-http://192.168.1.51:11434}"
sudo docker compose ps
