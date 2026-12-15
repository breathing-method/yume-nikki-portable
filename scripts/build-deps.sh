#!/usr/bin/env bash
# Build inih and liblcf for the PSP and install them into $PSPDEV/psp.
# external/fmt is the source of the libfmt.a installed in $PSPDEV/psp
# (built by hand once; liblcf and the Player link against it).
set -euo pipefail

source "$(dirname "$0")/env.sh"

if ! command -v psp-gcc >/dev/null; then
	echo "psp-gcc not found. Set PSPDEV to a pspdev installation." >&2
	exit 1
fi

mkdir -p "$PROJECT_ROOT/external" "$PROJECT_ROOT/build"

# ---------------------------------------------------------------- inih
INIH="$PROJECT_ROOT/external/inih"
if [ ! -d "$INIH" ]; then
	git clone --depth 1 https://github.com/benhoyt/inih.git "$INIH"
fi

if [ ! -f "$PSP_PREFIX/lib/libinih.a" ]; then
	echo "Building inih..."
	mkdir -p "$PROJECT_ROOT/build/inih"
	psp-gcc -O2 -fno-pie -c "$INIH/ini.c" -o "$PROJECT_ROOT/build/inih/ini.o"
	psp-ar rcs "$PROJECT_ROOT/build/inih/libinih.a" "$PROJECT_ROOT/build/inih/ini.o"
	cp "$PROJECT_ROOT/build/inih/libinih.a" "$PSP_PREFIX/lib/"
	cp "$INIH/ini.h" "$PSP_PREFIX/include/"
	cat > "$PSP_PREFIX/lib/pkgconfig/libinih.pc" <<EOF
prefix=$PSP_PREFIX
exec_prefix=\${prefix}
libdir=\${exec_prefix}/lib
includedir=\${prefix}/include

Name: inih
Description: Simple .INI file parser
Version: 62
Libs: -L\${libdir} -linih
Cflags: -I\${includedir}
EOF
fi

# ---------------------------------------------------------------- liblcf
LIBLCF="$PROJECT_ROOT/external/liblcf"
if [ ! -d "$LIBLCF" ]; then
	git clone --depth 1 https://github.com/EasyRPG/liblcf.git "$LIBLCF"
fi

if [ ! -f "$PSP_PREFIX/lib/liblcf.a" ]; then
	echo "Building liblcf..."
	psp-cmake -S "$LIBLCF" -B "$PROJECT_ROOT/build/liblcf" -G Ninja \
		-DCMAKE_BUILD_TYPE=Release \
		-DBUILD_SHARED_LIBS=OFF \
		-DLIBLCF_WITH_ICU=OFF \
		-DLIBLCF_WITH_XML=OFF \
		-DLIBLCF_ENABLE_TOOLS=OFF \
		-DLIBLCF_ENABLE_TESTS=OFF \
		-DLIBLCF_ENABLE_BENCHMARKS=OFF \
		-DLIBLCF_UPDATE_MIMEDB=OFF \
		-DLIBLCF_ENABLE_INSTALL=ON
	cmake --build "$PROJECT_ROOT/build/liblcf" -j"$(nproc)"
	cmake --install "$PROJECT_ROOT/build/liblcf"
fi

echo "PSP dependencies are installed in $PSP_PREFIX"
