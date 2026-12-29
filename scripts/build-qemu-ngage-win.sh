#!/usr/bin/env bash
# Build the EKA1 qemu-system-arm for Windows (docs/windows.md), the Windows twin of
# scripts/build-qemu-ngage.sh (same overlay, same patches, own tree so the Linux build is
# untouched). Run it from an MSYS2 MINGW64 shell, with the MinGW64 toolchain on PATH:
#   pacman -S mingw-w64-x86_64-gcc mingw-w64-x86_64-meson mingw-w64-x86_64-ninja \
#             mingw-w64-x86_64-pkgconf mingw-w64-x86_64-glib2 \
#             mingw-w64-x86_64-pixman mingw-w64-x86_64-zlib mingw-w64-x86_64-python
#   scripts/build-qemu-ngage-win.sh [clean]
# Output: build/qemu-ngage-win/build/qemu-system-arm.exe (+ the MinGW runtime DLLs it needs,
# copied beside it). Configure downloads QEMU's meson wraps (dtc, keycodemap) as the Linux
# build does, so the first run needs network.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
case "$(uname -s)" in
  *MINGW*|*MSYS*|*CYGWIN*) ;;
  *) echo "warning: this script wants an MSYS2 MINGW64 shell (uname: $(uname -s))" >&2 ;;
esac
VER=11.1.3
B=build/qemu-ngage-win
SRC=$B/qemu-$VER
mkdir -p "$B" build/logs downloads
if [ ! -f "downloads/qemu-$VER.tar.xz" ]; then
  echo ">> download qemu-$VER.tar.xz (sources.lock)"
  URL=$(awk -v n="qemu-$VER.tar.xz" '$2 == n {print $3}' sources.lock)
  PIN=$(awk -v n="qemu-$VER.tar.xz" '$2 == n {print $4}' sources.lock)
  curl -fSL --retry 5 -o "downloads/qemu-$VER.tar.xz" "$URL"
  echo "$PIN  downloads/qemu-$VER.tar.xz" | sha256sum -c --quiet && echo "   sha256 OK"
fi
if [ "${1:-}" = clean ] || [ ! -d "$SRC" ]; then
  rm -rf "$SRC" "$B/build"
  tar -C "$B" -xJf "downloads/qemu-$VER.tar.xz"
fi
cp src/qemu-ngage/hw/arm/ngage*.[ch] src/qemu-ngage/hw/arm/semc_simcard.[ch] src/qemu-ngage/hw/arm/nokia9500*.[ch] src/qemu-ngage/hw/arm/nokia7710*.[ch] src/qemu-ngage/hw/arm/nokia6630*.[ch] src/qemu-ngage/hw/arm/p910i*.[ch] src/qemu-ngage/hw/arm/p800*.[ch] src/qemu-ngage/hw/arm/nokia9210*.[ch] src/qemu-ngage/hw/arm/nokiac6*.[ch] "$SRC/hw/arm/"
# ngage-only QEMU changes (patches/qemu-ngage/*.patch); each is applied once per tree
for p in patches/qemu-ngage/*.patch; do
  [ -e "$p" ] || continue
  m="$SRC/.applied-$(basename "$p")"
  [ -f "$m" ] && continue
  patch -d "$SRC" -p1 --forward -s < "$p" && touch "$m"
done
grep -q 'config NGAGE' "$SRC/hw/arm/Kconfig" || cat >> "$SRC/hw/arm/Kconfig" <<'K'

config NGAGE
    bool
    default y
    depends on TCG && ARM
    select PFLASH_CFI01
    select OMAP
K
sed -i "/CONFIG_NGAGE/d" "$SRC/hw/arm/meson.build"
FILES=$(cd src/qemu-ngage/hw/arm && ls ngage*.c semc_simcard.c nokia9500*.c nokia7710*.c nokia6630*.c p800*.c p910i*.c nokia9210*.c nokiac6*.c | sed "s/.*/'&'/" | paste -sd, -)
sed -i "1a arm_common_ss.add(when: 'CONFIG_NGAGE', if_true: files($FILES))" "$SRC/hw/arm/meson.build"
mkdir -p "$B/build"; cd "$B/build"
if [ ! -f build.ninja ]; then
  # --disable-slirp: the EKA1 tools pass no -netdev; WASAPI audio comes with the default
  # Windows audio backends. --disable-werror: upstream MinGW warnings must not stop the build.
  "../qemu-$VER/configure" --target-list=arm-softmmu --disable-docs --disable-werror \
    --disable-plugins --disable-opengl --disable-slirp 2>&1 \
    | tee "$ROOT/build/logs/qemu-ngage-win-configure.log" | tail -3
fi
if ! ninja qemu-system-arm > "$ROOT/build/logs/qemu-ngage-win-build.log" 2>&1; then
  grep -E 'error|FAILED' "$ROOT/build/logs/qemu-ngage-win-build.log" | head -20
  echo "build failed: build/logs/qemu-ngage-win-build.log" >&2; exit 1
fi
grep -E 'ngage\.c.*warning' "$ROOT/build/logs/qemu-ngage-win-build.log" || true
# the runtime DLLs the exe needs, beside it (from the MinGW64 prefix it was linked against)
for dll in libglib-2.0-0.dll libgobject-2.0-0.dll libpixman-1-0.dll libpcre2-8-0.dll \
           libintl-8.dll libiconv-2.dll libzstd.dll libbz2-1.dll libz.dll \
           libgcrypt-20.dll libgpg-error-0.dll libcurl-4.dll libssl-3-x64.dll \
           libcrypto-3-x64.dll libssh2-1.dll libbrotlicommon.dll libbrotlidec.dll; do
  [ -f "/mingw64/bin/$dll" ] && cp -n "/mingw64/bin/$dll" . || true
done
ls -l qemu-system-arm.exe
