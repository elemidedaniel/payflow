#!/usr/bin/env bash
# Try the hosted multi-business site (signup, billing, operator console) on your own computer.
# Open http://localhost:8002 . A business gets an address like http://shop.localhost:8002 (Chrome opens these by itself).
cd "$(dirname "$0")"
python3 -m pip install -q -r requirements.txt
[ -f .env ] && set -a && . ./.env && set +a
export PAYFLOW_MULTI=1 PAYFLOW_BASE_DOMAIN="${PAYFLOW_BASE_DOMAIN:-localhost}" PAYFLOW_DATA="${PAYFLOW_DATA:-$(pwd)/data/hosted}"
if [ "${#PAYFLOW_OPERATOR_PASSWORD}" -lt 12 ]; then
  echo "Set PAYFLOW_OPERATOR_PASSWORD (12+ characters) in .env first, for example:"
  echo '  echo "PAYFLOW_OPERATOR_PASSWORD=choose-a-long-password" >> .env'
  exit 1
fi
mkdir -p "$PAYFLOW_DATA"
echo "Hosted PayFlow: http://localhost:8002   Operator console: http://localhost:8002/operator"
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8002
