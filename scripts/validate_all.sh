#!/usr/bin/env bash
# One-command reproduction: regenerate tasks (replay) + Harbor matrix + report.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v docker >/dev/null || { echo "Docker is required"; exit 1; }
command -v harbor >/dev/null || pip install "harbor==0.25.*"
crucible generate --llm replay
crucible matrix
cat validation/REPORT.md
