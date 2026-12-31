#!/usr/bin/env bash
# Recorrido de demo de tags-service (Django) contra el IdP real, solo con curl.
# Levanta antes user-service (:8000) y tags-service (:8003), o pasa las URL por entorno:
#   USER_SERVICE_URL=http://127.0.0.1:8100 TAGS_URL=http://127.0.0.1:8103 ./demo.sh

set -euo pipefail

IDP="${USER_SERVICE_URL:-http://127.0.0.1:8000}"
API="${TAGS_URL:-http://127.0.0.1:8003}"

json_field() {
  python3 -c 'import json, sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"
}

title() {
  printf '\n== %s ==\n' "$1"
}

req() {
  local method="$1" url="$2" token="${3:-}" data="${4:-}"
  local args=(-s -X "$method" "$url" -H 'Content-Type: application/json')
  if [[ -n "$token" ]]; then args+=(-H "Authorization: Bearer $token"); fi
  if [[ -n "$data" ]]; then args+=(-d "$data"); fi
  curl "${args[@]}" -w '\n   HTTP %{http_code}\n'
}

login() {
  local email="$1"
  curl -s -X POST "$IDP/api/tokens" -H 'Content-Type: application/json' \
    -d "{\"email\":\"$email\",\"password\":\"password\"}" | json_field token
}

title "1. Health (sin token, sin BD)"
req GET "$API/health"

title "2. Login en el IdP (user-service): un token para todos los servicios"
TOKEN_ANA=$(login "ana.torres@example.com")
echo "token de Ana (${#TOKEN_ANA} caracteres): ${TOKEN_ANA:0:12}..."
TOKEN_LUIS=$(login "luis.ramirez@example.com")
echo "token de Luis obtenido"

title "3. Crear tags (el user_id lo pone el sistema, no el cliente)"
BODY1=$(curl -s -X POST "$API/api/tags" -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $TOKEN_ANA" -d '{"name":"Urgente","color":"#ef4444","user_id":999}')
echo "$BODY1"
BODY2=$(curl -s -X POST "$API/api/tags" -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $TOKEN_ANA" -d '{"name":"Documentación","color":"#3b82f6"}')
echo "$BODY2"
ID1=$(echo "$BODY1" | json_field id)
ID2=$(echo "$BODY2" | json_field id)

title "4. Listar y editar (PUT parcial)"
req GET "$API/api/tags" "$TOKEN_ANA"
req PUT "$API/api/tags/$ID1" "$TOKEN_ANA" '{"status":"archived"}'

title "5. La frontera protege a Django igual que a FastAPI"
echo "-- sin token (401, sin ir al IdP):"
req GET "$API/api/tags"
echo "-- token inválido según el IdP (401):"
req GET "$API/api/tags" "token-inventado"
echo "-- status fuera de active|archived (422):"
req POST "$API/api/tags" "$TOKEN_ANA" '{"name":"Mal","status":"otro"}'
echo "-- tag inexistente (404):"
req GET "$API/api/tags/99999" "$TOKEN_ANA"
echo "-- tag de otro usuario (403, dueño lo pone el sistema):"
req GET "$API/api/tags/$ID1" "$TOKEN_LUIS"
echo "-- el listado de Luis está vacío aunque Ana ya tiene tags:"
req GET "$API/api/tags" "$TOKEN_LUIS"

title "6. Traza: X-Request-Id se respeta y cruza al IdP"
curl -s -D - -o /dev/null "$API/api/tags" -H "Authorization: Bearer $TOKEN_ANA" \
  -H 'X-Request-Id: demo-tags-manual' | grep -i '^x-request-id' | tr -d '\r'

title "7. Borrado (204) y limpieza de lo creado en la demo"
req DELETE "$API/api/tags/$ID1" "$TOKEN_ANA"
req GET "$API/api/tags/$ID1" "$TOKEN_ANA"
req DELETE "$API/api/tags/$ID2" "$TOKEN_ANA"
req GET "$API/api/tags" "$TOKEN_ANA"

printf '\nDemo terminada.\n'
