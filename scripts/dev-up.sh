#!/usr/bin/env bash
# Start the default local stack and wait until every service is healthy.
# Exits non-zero if a service fails or is not healthy within the time limit.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

readonly SERVICES=(postgres localstack keycloak)
readonly TIMEOUT_SECONDS=90

# Print a service's status: healthy, starting, unhealthy, exited, ...
service_status() {
  local container_id
  container_id="$(docker compose ps --all --quiet "$1")"
  if [[ -z "${container_id}" ]]; then
    echo "missing"
    return
  fi
  docker inspect \
    --format '{{if eq .State.Status "running"}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' \
    "${container_id}"
}

# Wait up to TIMEOUT_SECONDS for one service to report healthy.
wait_for_service() {
  local service="$1"
  local deadline=$((SECONDS + TIMEOUT_SECONDS))
  local status="unknown"

  printf 'Waiting for %-11s' "${service}"
  while ((SECONDS < deadline)); do
    status="$(service_status "${service}")"
    case "${status}" in
      healthy)
        echo " healthy"
        return 0
        ;;
      unhealthy | exited | dead | missing)
        break
        ;;
    esac
    printf '.'
    sleep 2
  done

  echo " FAILED (status: ${status})"
  docker compose logs --tail 30 "${service}" >&2
  return 1
}

docker compose up -d "${SERVICES[@]}"

failed=0
for service in "${SERVICES[@]}"; do
  wait_for_service "${service}" || failed=1
done

if ((failed)); then
  echo "One or more services are not healthy." >&2
  exit 1
fi

cat <<'EOF'

Odie local stack is ready:
  Postgres    localhost:5432          (odie / odie_dev_pw, database: odie)
  LocalStack  http://localhost:4566
  Keycloak    http://localhost:8080   (admin / admin)

Optional Langfuse: docker compose --profile observability up -d
EOF
