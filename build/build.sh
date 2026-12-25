#!/bin/bash
# Monta o AcharLegenda.exe (arquivo único, sem .bat/CMD/Python).
# Reaproveita o Python embutido + zig do Eu Quero Eu Posso, sem tocar nele.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$HOME/workspace/baixador-app/exe-build"
ZIG="$SRC/tools/ziglang/zig"
BUILD="$ROOT/build"
PAYLOAD="$BUILD/payload"
OUT="$HOME/workspace/your_files/AcharLegenda.exe"

# DLL do submenu do Explorer (versionada; ver menu/menu.c).
DLL_NAME="AcharLegendaMenu-1.2.5.dll"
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
      "$PAYLOAD/python/DLLs/_sqlite3.pyd" \
      "$PAYLOAD/python/DLLs/sqlite3.dll" \
      "$PAYLOAD/python/DLLs/_msi.pyd" \
      "$PAYLOAD/python/DLLs/_wmi.pyd" \
      "$PAYLOAD/python/tcl/"*.lib
find "$PAYLOAD" -name "__pycache__" -type d -prune -exec rm -rf {} +

# Executavel do processo com nome/logo/descricao proprios (copia do
# interpretador embutido com recursos trocados, como na v1.2.3 que o
# Carlos aprovou; se o antivirus bloquear, o lancador/DLL caem para
# o pythonw.exe de reserva). O pythonw.exe original e a licenca do
# Python ficam no payload (reserva/avisos).
python3 "$BUILD/make_process_exe.py" \
    --source "$PAYLOAD/python/pythonw.exe" \
    --icon "$BUILD/icon.ico" \
    --out "$PAYLOAD/python/AcharLegenda.exe" \
    --version 1.2.5
echo "processo do app: AcharLegenda.exe ($(stat -c%s "$PAYLOAD/python/AcharLegenda.exe") bytes)"
python3 - "$BUILD" "$PAYLOAD/python/AcharLegenda.exe" <<'PYEOF'
import json, subprocess, sys
info = json.loads(subprocess.check_output(
    [sys.executable, sys.argv[1] + "/make_process_exe.py",
     "--inspect", sys.argv[2]]))
version = next(r for r in info["resources"] if r["type"] == 16)
strings = version["strings"]
assert strings["FileDescription"] == "Achar Legenda", strings
assert strings["ProductName"] == "Achar Legenda", strings
assert strings["OriginalFilename"] == "AcharLegenda.exe", strings
assert strings["FileVersion"] == "1.2.5", strings
assert version["fixed"]["file_version"] == "1.2.5.0", version
group = next(r for r in info["resources"] if r["type"] == 14)
assert group["icon_sizes"] == [16, 20, 24, 32, 40, 48, 64, 128, 256], group
print("recursos do processo ok:", strings["FileDescription"],
      strings["FileVersion"], "icones", group["icon_sizes"])
PYEOF

# Confere o essencial no payload.
test -f "$PAYLOAD/python/AcharLegenda.exe"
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
"$ZIG" rc app.rc app.res 2>/dev/null || "$ZIG" rc /fo app.res app.rc
"$ZIG" cc -target x86_64-windows-gnu -O2 -DUNICODE -D_UNICODE -Wl,--subsystem,windows \
    -o launcher.exe launcher.c miniz.c app.res \
    -lcomctl32 -lshell32 -luser32 -lgdi32

python3 - <<'PY'
import os, struct
launcher = open("launcher.exe", "rb").read()
payload = open("payload.zip", "rb").read()
offset = len(launcher)
footer = b"BUSCADOR_LEGENDAS_V1" + struct.pack("<QQ", offset, len(payload)) + b"\0" * 4
assert len(footer) == 40
out = os.path.expanduser("~/workspace/your_files/AcharLegenda.exe")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "wb") as f:
    f.write(launcher)
    f.write(payload)
    f.write(footer)
print("exe:", out, os.path.getsize(out), "bytes")
PY
sha256sum "$OUT"
