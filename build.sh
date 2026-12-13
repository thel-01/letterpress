#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYINSTALLER_CONFIG_DIR="$PWD/tmp/pyinstaller"
./compile.sh
"${PYTHON:-.venv/bin/python}" -m PyInstaller --noconfirm --clean --onefile --name letterpress \
  --distpath "$PWD/dist" --specpath "$PWD/tmp" --workpath "$PWD/tmp/build" \
  --exclude-module ssl --exclude-module _ssl --exclude-module _hashlib \
  --exclude-module PIL.AvifImagePlugin --exclude-module PIL.WebPImagePlugin \
  --exclude-module PIL.ImageCms --exclude-module PIL._imagingcms \
  --exclude-module PIL._avif --exclude-module PIL._webp \
  --collect-all pypdfium2_raw --add-binary "$PWD/src/press.dylib:." \
  "$PWD/src/letterpress.py"
codesign --verify --strict dist/letterpress
"${PYTHON:-.venv/bin/python}" tests/targets.py dist/letterpress
