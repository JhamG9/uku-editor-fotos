#!/bin/bash
# Compila rawpy contra LibRaw de GitHub (master), porque el rawpy de PyPI trae LibRaw 0.22.2,
# que todavía no lee la Sony A7 V (ILCE-7M5), la cámara del autor.
# Deja el wheel en build/wheels/ y lo instala en backend/.venv.
# Cuando salga un rawpy en PyPI que lea la A7 V, este script sobra: basta con «pip install rawpy».
#
# Uso: tools/rawpy/compilar.sh
# No incluye los paquetes de demosaico GPL de LibRaw (RAWPY_BUILD_GPL_CODE queda apagado).
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$PWD"

LIBRAW_COMMIT="09ae086"        # LibRaw master, 2026-12-07 (ya trae ILCE-7M5)
RAWPY_COMMIT="2705f5b"         # rawpy main, 2026-10-31
SRC="$ROOT/build/rawpy"
PY="$ROOT/backend/.venv/bin/python"
TOOLS="$ROOT/build/rawpy-herramientas"     # entorno solo para compilar (cmake, cython)

[ -x "$PY" ] || { echo "✗ Falta backend/.venv: abre Uku.app una vez o crea el entorno"; exit 1; }

clone() {  # clone <url> <carpeta> <commit>
  if [ ! -d "$2/.git" ]; then git clone -q "$1" "$2"; fi
  git -C "$2" fetch -q origin && git -C "$2" checkout -q "$3"
}

echo "▸ Fuentes (rawpy $RAWPY_COMMIT, LibRaw $LIBRAW_COMMIT)"
mkdir -p "$SRC"
clone https://github.com/letmaik/rawpy.git "$SRC/rawpy" "$RAWPY_COMMIT"
clone https://github.com/LibRaw/LibRaw.git "$SRC/rawpy/external/LibRaw" "$LIBRAW_COMMIT"
git -C "$SRC/rawpy" submodule update -q --init external/LibRaw-cmake

echo "▸ Herramientas de compilación"
[ -x "$TOOLS/bin/python" ] || "$PY" -m venv "$TOOLS"
"$TOOLS/bin/pip" install -q --disable-pip-version-check cmake cython "numpy>=2" setuptools wheel

echo "▸ Compilando (unos minutos)"
rm -rf "$SRC/rawpy/external/LibRaw-cmake/build"
mkdir -p "$ROOT/build/wheels" && rm -f "$ROOT"/build/wheels/rawpy-*.whl
( cd "$SRC/rawpy" && PATH="$TOOLS/bin:$PATH" "$TOOLS/bin/pip" wheel -q --no-build-isolation --no-deps . -w "$ROOT/build/wheels" )

echo "▸ Instalando en backend/.venv"
"$PY" -m pip install -q --disable-pip-version-check --force-reinstall --no-deps "$ROOT"/build/wheels/rawpy-*.whl
"$PY" -c "import rawpy; print('rawpy', rawpy.__version__, '· LibRaw', rawpy.libraw_version)"
