#!/usr/bin/env bash
# ハンズオンの環境を冪等に作る。
#   scripts/setup.sh --profile <p> --catalog <c> [--shared-schema shared] [--storage s3|volume] [...]
# 引数の一覧: scripts/setup.sh --help
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
command -v databricks >/dev/null || { echo "databricks CLI が必要です" >&2; exit 1; }
PY="${PYTHON:-python3}"
exec "$PY" "$ROOT/scripts/setup.py" "$@"
