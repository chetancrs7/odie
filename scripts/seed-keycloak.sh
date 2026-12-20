#!/usr/bin/env bash
# Import the Odie realm through the Keycloak admin API, for when the automatic
# `--import-realm` did not run. Safe to re-run: an existing realm is left alone.
#
# Optional overrides: KEYCLOAK_URL, KEYCLOAK_ADMIN, KEYCLOAK_ADMIN_PASSWORD
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

readonly KEYCLOAK_URL="${KEYCLOAK_URL:-http://localhost:8080}"
readonly ADMIN_USER="${KEYCLOAK_ADMIN:-admin}"
readonly ADMIN_PASSWORD="${KEYCLOAK_ADMIN_PASSWORD:-admin}"
readonly REALM="odie"
readonly REALM_FILE="infra/keycloak/realm-export.json"

# 1. Fetch an admin access token from the master realm.
echo "Requesting an admin token from ${KEYCLOAK_URL}..."
token_response="$(
  curl -fsS -X POST "${KEYCLOAK_URL}/realms/master/protocol/openid-connect/token" \
    --data-urlencode "grant_type=password" \
    --data-urlencode "client_id=admin-cli" \
    --data-urlencode "username=${ADMIN_USER}" \
    --data-urlencode "password=${ADMIN_PASSWORD}"
)"
token="$(sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p' <<<"${token_response}")"
if [[ -z "${token}" ]]; then
  echo "Keycloak did not return an access token." >&2
  exit 1
fi

# 2. Stop here if the realm already exists.
status="$(
  curl -sS -o /dev/null -w '%{http_code}' \
    -H "Authorization: Bearer ${token}" \
    "${KEYCLOAK_URL}/admin/realms/${REALM}"
)"
case "${status}" in
  200)
    echo "Realm '${REALM}' already exists; nothing to do."
    exit 0
    ;;
  404) ;;
  *)
    echo "Unexpected HTTP ${status} while looking up realm '${REALM}'." >&2
    exit 1
    ;;
esac

# 3. Import the realm.
curl -fsS -X POST "${KEYCLOAK_URL}/admin/realms" \
  -H "Authorization: Bearer ${token}" \
  -H "Content-Type: application/json" \
  --data-binary "@${REALM_FILE}"
echo "Realm '${REALM}' imported."
