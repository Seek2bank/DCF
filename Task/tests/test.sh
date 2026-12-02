#!/bin/bash
set -euo pipefail
mkdir -p /logs/verifier
python /tests/verifiers/run.py --task / --workspace /app --output-dir /logs/verifier --complete
