#!/usr/bin/env bash
set -e

SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${APPDATA}/QGIS/QGIS3/profiles/default/python/plugins/auto_spline"

mkdir -p "$DEST/docs" "$DEST/test"

cp "$SRC"/*.py "$SRC"/metadata.txt "$SRC"/icon*.png "$DEST/"
cp "$SRC"/docs/*.md "$DEST/docs/" 2>/dev/null || true
cp "$SRC"/test/*.py "$DEST/test/" 2>/dev/null || true

rm -rf "$DEST/__pycache__" "$DEST"/*/__pycache__
find "$DEST" -name "*.pyd" -delete

echo "Deployed to $DEST"
