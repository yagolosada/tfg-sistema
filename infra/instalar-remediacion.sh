#!/bin/sh
set -eu

base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$base"
ollama_url=${1:-http://192.168.1.51:11434}
gateway=$(sudo docker network inspect tfg-operaciones_default --format '{{(index .IPAM.Config 0).Gateway}}')

sudo install -d -m 0755 /opt/tfg-remediacion/remediacion
sudo install -m 0644 remediacion/incidentes.py remediacion/politica.py remediacion/servicio.py \
    /opt/tfg-remediacion/remediacion/
sudo install -m 0644 remediacion/tfg-remediacion.service /etc/systemd/system/
sudo install -d -m 0755 /etc/systemd/system/tfg-remediacion.service.d
printf '[Service]\nReadWritePaths="%s/api/estado"\nInaccessiblePaths="%s/api/privado"\n' "$base" "$base" |
    sudo tee /etc/systemd/system/tfg-remediacion.service.d/10-proxy.conf >/dev/null
if sudo test -f /etc/tfg-remediacion.env; then
    token=$(sudo sed -n 's/^TFG_REMEDIACION_TOKEN=//p' /etc/tfg-remediacion.env)
else
    token=$(openssl rand -hex 32)
fi
{
    printf 'TFG_COMPOSE_DIR="%s"\n' "$base"
    printf 'TFG_OLLAMA_URL=%s\n' "$ollama_url"
    printf 'TFG_LISTEN=%s\n' "$gateway"
    printf 'TFG_REMEDIACION_TOKEN=%s\n' "$token"
} | sudo sh -c 'umask 077; cat > /etc/tfg-remediacion.env'
sudo systemctl daemon-reload
sudo systemctl enable tfg-remediacion.service
sudo systemctl restart tfg-remediacion.service
intento=0
until curl -fs --max-time 2 "http://$gateway:8079/healthz" >/dev/null; do
    intento=$((intento + 1))
    if [ "$intento" -ge 20 ]; then
        printf 'El ejecutor no respondió. Revisar la unidad tfg-remediacion.\n' >&2
        exit 1
    fi
    sleep 1
done

keep=http://127.0.0.1:8080
auth='Authorization: Bearer laboratorio-local'
respuesta=$(curl -fsS -H "$auth" -F file=@keep/remediacion.yaml "$keep/workflows?lookup_by_name=true")
id=$(printf '%s' "$respuesta" | python3 -c 'import json,sys; print(json.load(sys.stdin)["workflow_id"])')
printf '{"remediation_url":"http://%s:8079/evaluar","remediation_token":"%s"}' "$gateway" "$token" |
    curl -fsS -H "$auth" -H 'Content-Type: application/json' --data-binary @- "$keep/workflows/$id/secrets"
printf '\nFlujo de Keep configurado: %s\n' "$id"
