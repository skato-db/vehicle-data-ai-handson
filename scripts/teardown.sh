#!/usr/bin/env bash
# setup.sh が作ったものを片付ける。既定は一覧を出すだけ。--yes で消す。
#   scripts/teardown.sh --profile <p> --catalog <c> [--shared-schema shared] [--with-s3] --yes
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec "${PYTHON:-python3}" "$ROOT/scripts/teardown.py" "$@"
