#!/usr/bin/env bash
# demo.sh — Ground Control quick demo
#
# Compares direct / dtn / topology_gateway on the OneWeb-inspired scenario
# (60 satellites, 12 ground stations) and prints key metrics to stdout.
#
# Usage:
#   ./demo.sh
#   ./demo.sh examples/oneweb_demo.json
#   POLICIES="direct,dtn" ./demo.sh

set -euo pipefail

SCENARIO="${1:-examples/oneweb_demo.json}"
POLICIES="${POLICIES:-direct,dtn,topology_gateway}"
OUT_DIR="${OUT_DIR:-runs/demo}"

# Activate venv if present
if [[ -z "${VIRTUAL_ENV:-}" && -f ".venv/bin/activate" ]]; then
    source ".venv/bin/activate"
fi

# Install if needed
if ! python -c "import ground_control" 2>/dev/null; then
    echo "[demo.sh] Installing ground_control..."
    pip install -q -e ".[dev]"
fi

echo ""
echo "============================================"
echo "  Ground Control — Policy Comparison Demo"
echo "============================================"
echo "  Scenario : $SCENARIO"
echo "  Policies : $POLICIES"
echo "  Output   : $OUT_DIR"
echo "============================================"
echo ""

ground-control compare \
    --scenario "$SCENARIO" \
    --policies "$POLICIES" \
    --out "$OUT_DIR"

echo ""
echo "Full results: $OUT_DIR/compare.json"
