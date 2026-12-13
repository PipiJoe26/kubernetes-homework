#!/usr/bin/env bash
set -e

RELEASE_NAME="webapp"
CHART_DIR="./helm/N09HUIHW"
NAMESPACE="n09hui"

if ! command -v helm &> /dev/null; then
    echo "Error: Helm is not installed."
    exit 1
fi

echo "Deploying/upgrading Helm release '${RELEASE_NAME}' into namespace '${NAMESPACE}'..."
helm upgrade --install "${RELEASE_NAME}" "${CHART_DIR}" \
  --namespace "${NAMESPACE}" \
  --create-namespace

echo ""
echo "Current Helm release status:"
helm status "${RELEASE_NAME}" -n "${NAMESPACE}"
