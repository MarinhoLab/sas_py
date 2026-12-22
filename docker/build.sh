#!/usr/bin/env bash
# Full build + test pipeline for marinholab-sas-core:
#   1. Install the package with the usual command (pip, CMake build of _core)
#   2. Run the tests in tests/, which also run the example commands
set -euo pipefail
cd "$(dirname "$0")/.."

echo "=== pip install . --no-build-isolation ==="
python3 -m pip install --no-cache-dir --break-system-packages . --no-build-isolation

# Run the tests from a neutral directory so `import marinholab` resolves to
# the *installed* package in site-packages, not the source tree in /opt/sas_py
# (which would shadow it and lacks the compiled _core extension).
cd /root

echo "=== Tests ==="
python3 -m pytest -v -rs /opt/sas_py/tests

echo "=== ALL CHECKS PASSED ==="
