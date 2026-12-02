#!/bin/bash
set -euo pipefail
cp /solution/model.py /app/model.py
cp /solution/build.py /app/build.py
python /app/build.py
