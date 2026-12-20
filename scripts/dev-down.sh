#!/usr/bin/env bash
# Stop the local stack, including Langfuse if it is running. Volumes are kept;
# use `make clean` to delete the data as well.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

docker compose --profile observability down
