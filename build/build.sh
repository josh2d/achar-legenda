#!/bin/bash
# Monta o AcharLegenda.exe (arquivo único, sem .bat/CMD/Python).
# Reaproveita o Python embutido + zig do Eu Quero Eu Posso, sem tocar nele.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$HOME/workspace/baixador-app/exe-build"
ZIG="$SRC/tools/ziglang/zig"
BUILD="$ROOT/build"
PAYLOAD="$BUILD/payload"
OUT="${OUT:-$HOME/workspace/your_files/AcharLegenda.exe}"

# DLL do submenu do Explorer (versionada; ver menu/menu.c).
DLL_NAME="AcharLegendaMenu-1.3.7.dll"
# Logo embutida na DLL (recurso 1) para o item do menu + no .exe.
cp "$ROOT/app/icon.ico" "$BUILD/icon.ico"
(cd "$BUILD" && "$ZIG" rc ../menu/menu.rc menu.res)
"$ZIG" cc -target x86_64-windows-gnu -O2 -shared \
    -DUNICODE -D_UNICODE -Wall -Wextra \
    -o "$BUILD/$DLL_NAME" "$ROOT/menu/menu.c" "$ROOT/menu/menu.def" \
    "$BUILD/menu.res" \
    -lole32 -lshell32 -luser32 -lgdi32 -ladvapi32 -luuid
echo "dll do submenu: $DLL_NAME ($(stat -c%s "$BUILD/$DLL_NAME") bytes)"

rm -rf "$PAYLOAD"
mkdir -p "$PAYLOAD/app" "$PAYLOAD/python"
cp "$ROOT/app/app.py" "$ROOT/app/legendas_core.py" \
   "$ROOT/app/icon.ico" "$ROOT/app/icon.png" \
   "$BUILD/$DLL_NAME" "$PAYLOAD/app/"

# Python enxuto: sem site-packages pesados (spotDL/yt-dlp etc.).
cp -a "$SRC/payload/python/." "$PAYLOAD/python/"
rm -rf "$PAYLOAD/python/Lib/site-packages" \
       "$PAYLOAD/python/Lib/ensurepip" \
       "$PAYLOAD/python/Lib/idlelib" \
       "$PAYLOAD/python/Lib/lib2to3" \
       "$PAYLOAD/python/Lib/test" \
       "$PAYLOAD/python/Lib/curses" \
       "$PAYLOAD/python/Lib/turtledemo" \
       "$PAYLOAD/python/tcl/tix8.4.3" \
       "$PAYLOAD/python/Scripts"
rm -f "$PAYLOAD/python/DLLs/_test"*.pyd \
      "$PAYLOAD/python/DLLs/_ctypes_test.pyd" \
      "$PAYLOAD/python/DLLs/_sqlite3.pyd" \
      "$PAYLOAD/python/DLLs/sqlite3.dll" \
      "$PAYLOAD/python/DLLs/_msi.pyd" \
      "$PAYLOAD/python/DLLs/_wmi.pyd" \
      "$PAYLOAD/python/tcl/"*.lib
find "$PAYLOAD" -name "__pycache__" -type d -prune -exec rm -rf {} +
# Executaveis que o app nao usa fora do pacote (v1.3.0, menos
# gatilho de antivirus): python.exe de console e lancadores do
# venv. So fica o pythonw.exe original, intacto.
rm -f "$PAYLOAD/python/python.exe" \
      "$PAYLOAD/python/Lib/venv/scripts/nt/python.exe" \
      "$PAYLOAD/python/Lib/venv/scripts/nt/pythonw.exe"

# SEM interpretador remendado (v1.3.0): ate a v1.2.9 o build gerava
# python/AcharLegenda.exe (copia do pythonw com recursos trocados)
# e o Defender bloqueou o download da v1.2.8 como "Cavalo de
# Troia" (falso positivo). Agora so vai o pythonw.exe ORIGINAL,
# byte a byte igual ao da distribuicao do Python embutido; no
# Gerenciador de Tarefas aparece "Python" (Carlos aceitou).
cmp "$SRC/payload/python/pythonw.exe" "$PAYLOAD/python/pythonw.exe" \
    && echo "pythonw.exe original intacto (sem remendo)"

# Confere o essencial no payload.
test ! -e "$PAYLOAD/python/AcharLegenda.exe"
test ! -e "$PAYLOAD/python/python.exe"
test -f "$PAYLOAD/python/pythonw.exe"
test -f "$PAYLOAD/python/LICENSE.txt"
test -f "$PAYLOAD/python/DLLs/_tkinter.pyd"
test -f "$PAYLOAD/python/DLLs/_ssl.pyd"
test -d "$PAYLOAD/python/Lib/tkinter"
test -f "$PAYLOAD/python/Lib/zipfile/__init__.py"
test -f "$PAYLOAD/app/$DLL_NAME"

cd "$PAYLOAD"
python3 - <<'PY'
import os, zipfile
with zipfile.ZipFile("../payload.zip", "w", zipfile.ZIP_DEFLATED,
                     compresslevel=9) as zf:
    for root, dirs, files in os.walk("."):
        for name in files:
            path = os.path.join(root, name)
            zf.write(path, os.path.relpath(path, "."))
print("payload.zip ok")
PY

cd "$BUILD"
# payload.zip entra como recurso RCDATA (app.rc), dentro da secao
# .rsrc do PE: NADA anexado depois do fim do executavel (overlay
# era gatilho de antivirus). --build-id=none tira a secao
# .buildid tipica de toolchain nao-Microsoft.
"$ZIG" rc app.rc app.res 2>/dev/null || "$ZIG" rc /fo app.res app.rc
mkdir -p "$(dirname "$OUT")"
"$ZIG" cc -target x86_64-windows-gnu -O2 -DUNICODE -D_UNICODE \
    -Wl,--subsystem,windows -Wl,--build-id=none \
    -o "$OUT" launcher.c miniz.c app.res \
    -lcomctl32 -lshell32 -luser32 -lgdi32
echo "exe: $OUT ($(stat -c%s "$OUT") bytes)"
sha256sum "$OUT"

# Confere a estrutura do PE final: sem overlay, com manifesto,
# versao e o payload como recurso.
python3 - "$OUT" <<'PYEOF'
import struct, sys
d = open(sys.argv[1], "rb").read()
pe = struct.unpack_from("<I", d, 0x3c)[0]
nsec = struct.unpack_from("<H", d, pe + 6)[0]
opt = pe + 24
magic = struct.unpack_from("<H", d, opt)[0]
dd = opt + (112 if magic == 0x20b else 96)
rsrc_rva, rsrc_size = struct.unpack_from("<II", d, dd + 2 * 8)
cert = struct.unpack_from("<II", d, dd + 4 * 8)
secs = []
for i in range(nsec):
    o = opt + struct.unpack_from("<H", d, pe + 20)[0] + i * 40
    name = d[o:o + 8].rstrip(b"\0").decode()
    raw, ptr = struct.unpack_from("<II", d, o + 16)
    vsize, vaddr = struct.unpack_from("<II", d, o + 8)
    secs.append((name, ptr, raw, vaddr, vsize))
end = max(ptr + raw for _n, ptr, raw, _v, _s in secs)
overlay = len(d) - end
print("secoes:", [n for n, *_ in secs])
print("overlay:", overlay, "bytes; .rsrc:", rsrc_size,
      "bytes; certificado:", cert)
assert overlay == 0, "overlay presente!"
assert rsrc_size > 10_000_000, "payload nao esta no .rsrc"
assert b"asInvoker" in d, "manifesto sem asInvoker"
assert "Achar Legenda".encode("utf-16le") in d
assert "1.3.7".encode("utf-16le") in d
print("PE ok: sem overlay, payload no recurso, manifesto presente")
PYEOF
