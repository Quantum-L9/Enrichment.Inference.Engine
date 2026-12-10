#!/usr/bin/env bash
# S03: run the sweep consumer probe inside the Gate image on the control network,
# as drive.sh runs a driver scenario. The probe reuses the driver's GateClient.
#   bash sweep_probe.sh ['<json args>']
set -Eeuo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RAIL="$(dirname "$HERE")"
ENV_FILE="${GL_ENV_FILE:-${GL_STATE_DIR:-/root/l9e2e/gate_loop}/run.env}"
set -a
# shellcheck source=/dev/null
. "$ENV_FILE"
set +a
docker run --rm --network l9e2e_control \
  -v "$HERE/gate_loop_driver.py:/gl/driver/gate_loop_driver.py:ro" \
  -v "$RAIL/probes/sweep_consumer_probe.py:/gl/probes/sweep_consumer_probe.py:ro" \
  -e GATE_URL=http://gate:9000 -e HTTPS_PROXY= -e https_proxy= \
  -e GL_DRIVER_DIR=/gl/driver \
  -e GL_SIGNING="${GL_SIGNING:-ed25519}" -e GL_HMAC_ALL_JSON \
  -e GL_ALL_PUBLIC_KEYS_JSON -e GL_PRIV_ODOO -e GL_PRIV_OP -e GL_PRIV_ROGUE -e GL_PRIV_EIE -e GL_PRIV_CEG -e GL_PRIV_OBSW \
  --entrypoint python l9e2e/gate:local /gl/probes/sweep_consumer_probe.py "${1:-{\}}" \
  | tee /dev/stderr \
  | python3 -c 'import json, sys
lines = [line for line in sys.stdin.read().splitlines() if line.strip()]
verdict = json.loads(lines[-1]).get("verdict") if lines else None
sys.exit(0 if verdict == "PASS" else 1)'
