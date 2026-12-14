#!/usr/bin/env bash
# docs/diagrams/*.html の図を PNG にして notebooks/images に置く（開発者向け）。
# Databricks のノートブックの Markdown は Mermaid を描かないため、HTML で描いた図を画像にして埋め込む。
# 画像の高さは、各 HTML の <meta name="height" content="..."> で決める。
set -euo pipefail
cd "$(dirname "$0")/.."
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
out=notebooks/images

for f in docs/diagrams/*.html; do
  name=$(basename "$f" .html)
  h=$(sed -n 's/.*<meta name="height" content="\([0-9]*\)".*/\1/p' "$f")
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=2 \
    --window-size=1400,"${h:-900}" --screenshot="$PWD/$out/$name.png" "file://$PWD/$f" >/dev/null 2>&1
  echo "-> $out/$name.png"
done
