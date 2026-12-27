#!/bin/bash
# Teste E2E no Wine, sem usar o PC do Carlos (v1.2.6 Achar Legenda):
# 1) copia limpa: abrir AcharLegenda.exe sem argumentos instala o
#    submenu, mostra o avisinho e FECHA SOZINHO (medido);
# 2) migracao simulada da v1.2.5 (DLL antiga registrada, sem o
#    python/AcharLegenda.exe, config com chave, cache da versao
#    antiga): abrir o novo exe atualiza, fecha sozinho e preserva
#    config;
# 3) harness COM com o exemplo do Carlos (Linda.Linda.Linda...):
#    caixinha lista na ordem nova, sem reaproveitar o cache antigo;
# 4) harness COM Sunny Dancer invoca uma legenda: .srt baixado ao
#    lado do video (continua funcionando apos fechar);
# 5) caixinha de novo vem do cache v7 (rapida);
# 6) janela completa (--gui pelo python/AcharLegenda.exe) abre e
#    FICA aberta ate fechar, com o processo mostrando o nome novo;
# 7) remover/instalar o submenu pelos modos do app;
# 8) AcharLegenda.exe renomeado bloqueado/corrompido (erro da
#    v1.2.2 no PC do Carlos): lancador e DLL usam a reserva
#    pythonw.exe e o app abre/busca normalmente.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WINE_DIR="$HOME/workspace/baixador-app/exe-build/wine-portable/bin"
WINE_BIN="$WINE_DIR/wine"
ZIG="$HOME/workspace/baixador-app/exe-build/tools/ziglang/zig"
EXE="$HOME/workspace/your_files/AcharLegenda.exe"
export WINEPREFIX="$ROOT/build/wineprefix-test"
export WINEDEBUG=-all
export WINEDLLOVERRIDES="mscoree,mshtml="
export DISPLAY=:99
export LANG=C.utf8
export LC_ALL=C.utf8
# Copia de amostra com tamanho de video de verdade (>=128KiB) para
# a busca por impressao digital (hash) rodar de verdade no helper.
SAMPLE_DIR="/tmp/achar-legenda-amostra"
mkdir -p "$SAMPLE_DIR"
cp "$ROOT/amostra/Sunny.Dancer.2026.720p.WEBRip.x264.AAC.mkv" "$SAMPLE_DIR/"
truncate -s 262144 "$SAMPLE_DIR/Sunny.Dancer.2026.720p.WEBRip.x264.AAC.mkv"
SAMPLE="$SAMPLE_DIR/Sunny.Dancer.2026.720p.WEBRip.x264.AAC.mkv"
LINDA="$ROOT/amostra/Linda.Linda.Linda.2005.1080p.BluRay.x264.AAC5.1-[YTS.GG - YTS.BZ].mkv"
LINDA_SRT="${LINDA%.mkv}.srt"
WIN_LINDA="Z:${LINDA//\//\\}"
touch "$LINDA"
rm -f "$LINDA_SRT"
SRT="${SAMPLE%.mkv}.srt"
WIN_SAMPLE="Z:${SAMPLE//\//\\}"
WIN_SRT="Z:${SRT//\//\\}"
SHOT="$HOME/workspace/your_files/AcharLegenda-preview.png"
LOG="$ROOT/build/wine-submenu.log"
CLSID="{7B3F2A91-4C6D-4E8A-9F21-5A8C3D6E1B47}"
FAIL=0

rm -rf "$WINEPREFIX"
cp "$SRT" /tmp/sunny-srt-backup.srt 2>/dev/null || true
rm -f "$SRT"
Xvfb :99 -screen 0 1280x900x24 >/dev/null 2>&1 &
XVFB_PID=$!
sleep 2
cleanup() {
    "$WINE_DIR/wineserver" -k 2>/dev/null
    sleep 2
    kill $XVFB_PID 2>/dev/null
    cp /tmp/sunny-srt-backup.srt "$SRT" 2>/dev/null || true
}
trap cleanup EXIT
kill_wine() { "$WINE_DIR/wineserver" -k 2>/dev/null; sleep 3; }

app_running() {
    # Processo do app (launcher ou pythonw com app.py) ainda vivo?
    ps -eo args 2>/dev/null | grep -iE "AcharLegenda\.exe|app\.py" \
        | grep -v grep | grep -v test-wine >/dev/null
}

# Abre o exe sem argumentos e mede ate fechar sozinho.
# Ecoa os segundos; retorna 1 se passar do teto.
run_exe_install_close() {
    local teto=${1:-90}
    local inicio fim
    inicio=$(date +%s)
    "$WINE_BIN" "$EXE" >/tmp/achar-wine-exe.log 2>&1 &
    sleep 3
    while app_running; do
        if [ $(( $(date +%s) - inicio )) -gt "$teto" ]; then
            echo "TIMEOUT"
            return 1
        fi
        sleep 1
    done
    fim=$(date +%s)
    echo $(( fim - inicio ))
    return 0
}

echo "== 0) compila o harness COM =="
"$ZIG" cc -target x86_64-windows-gnu -O2 -municode \
    -DUNICODE -D_UNICODE -Wall -Wextra \
    -o "$ROOT/build/menu_harness.exe" "$ROOT/tests/menu_harness.c" \
    -lole32 -lshell32 -luser32 -lgdi32 -luuid || FAIL=1

echo "== 1) copia limpa: exe instala e fecha sozinho =="
TEMPO=$(run_exe_install_close 120) || FAIL=1
echo "exe sem argumentos fechou sozinho em: ${TEMPO}s"
INSTALL=$(find "$WINEPREFIX/drive_c/users" -maxdepth 5 \
    -name "BuscadorDeLegendas" -type d 2>/dev/null | head -1)
echo "extraido em: $INSTALL"
echo "versao: $(cat "$INSTALL/.versao" 2>/dev/null)"
[ "$(cat "$INSTALL/.versao" 2>/dev/null)" = "1.2.6" ] || FAIL=1
ls "$INSTALL/app" | grep -i dll || { echo "DLL NAO encontrada"; FAIL=1; }
ls -l "$INSTALL/python/AcharLegenda.exe" || { echo "FALHA: sem python/AcharLegenda.exe"; FAIL=1; }
python3 "$ROOT/build/make_process_exe.py" --inspect \
    "$INSTALL/python/AcharLegenda.exe" | grep -E \
    'FileDescription|ProductName|OriginalFilename|FileVersion' -A0 \
    | head -n 8
echo "-- registro do submenu (.mkv) --"
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shellex\\ContextMenuHandlers\\AcharLegenda" 2>/dev/null || FAIL=1
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\CLSID\\$CLSID" /ve 2>/dev/null
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\CLSID\\$CLSID\\InprocServer32" /s 2>/dev/null
echo "-- nome antigo (nao deve existir) --"
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shellex\\ContextMenuHandlers\\BuscadorDeLegendas" >/dev/null 2>&1; then
    echo "FALHA: handler antigo duplicado"; FAIL=1
else
    echo "ok: sem handler antigo"
fi
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\BuscadorDeLegendas" >/dev/null 2>&1; then
    echo "FALHA: item simples antigo duplicado"; FAIL=1
else
    echo "ok: sem item simples antigo"
fi
WIN_INSTALL="C:${INSTALL#$WINEPREFIX/drive_c}"
WIN_INSTALL="${WIN_INSTALL//\//\\}"
echo -n "menu-status: "
"$WINE_BIN" "$WIN_INSTALL\\python\\python.exe" \
    "$WIN_INSTALL\\app\\app.py" --menu-status 2>/dev/null
kill_wine

echo "== 2) migracao simulada da v1.2.5 =="
# Estado v1.2.5: handler atual mas DLL antiga registrada, sem o
# executavel do processo com nome bonito, config com chave,
# marcador de versao antigo e cache da versao antiga com item
# falso para o exemplo do Carlos.
"$WINE_BIN" "$WIN_INSTALL\\python\\python.exe" \
    "$WIN_INSTALL\\app\\app.py" --remove-menu >/dev/null 2>&1
"$WINE_BIN" reg add \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shellex\\ContextMenuHandlers\\AcharLegenda" \
  /ve /d "$CLSID" /f >/dev/null 2>&1
"$WINE_BIN" reg add \
  "HKCU\\Software\\Classes\\CLSID\\$CLSID\\InprocServer32" \
  /ve /d "$WIN_INSTALL\\app\\AcharLegendaMenu-1.2.5.dll" /f >/dev/null 2>&1
mkdir -p "$INSTALL/cache"
OLD_CACHE=$(python3 -c '
import sys
key=(sys.argv[1]+"|pt-BR|cache-v6").encode()
h=0xCBF29CE484222325
for b in key:
    h ^= b; h=(h*0x100000001B3)&0xFFFFFFFFFFFFFFFF
print("submenu-v6-%016x.json"%h)' "$WIN_LINDA")
printf '{"version":"1.2.5","video":"%s","status":"ok","items":[{"label":"CACHE ANTIGO FALSO","source":"X","release":"falso","download":{"kind":"url","url":"https://exemplo.com/x.srt"}}]}' "$WIN_LINDA" > "$INSTALL/cache/$OLD_CACHE"
echo "cache antigo plantado: $OLD_CACHE"
printf '{"menu_installed": true, "opensubtitles_key": "chave-de-teste"}' \
    > "$INSTALL/app/config.json"
printf '1.2.5' > "$INSTALL/.versao"
rm -f "$INSTALL/python/AcharLegenda.exe"
kill_wine
TEMPO=$(run_exe_install_close 120) || FAIL=1
echo "exe da migracao fechou sozinho em: ${TEMPO}s"
echo "versao apos migrar: $(cat "$INSTALL/.versao" 2>/dev/null)"
echo -n "menu-status apos migrar: "
"$WINE_BIN" "$WIN_INSTALL\\python\\python.exe" \
    "$WIN_INSTALL\\app\\app.py" --menu-status 2>/dev/null
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shellex\\ContextMenuHandlers\\BuscadorDeLegendas" >/dev/null 2>&1; then
    echo "FALHA: handler antigo continuou apos migracao"; FAIL=1
else
    echo "ok: handler antigo removido na migracao"
fi
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\BuscadorDeLegendas" >/dev/null 2>&1; then
    echo "FALHA: item simples antigo continuou apos migracao"; FAIL=1
else
    echo "ok: item simples antigo removido na migracao"
fi
echo "config preservada: $(cat "$INSTALL/app/config.json")"
grep -q "chave-de-teste" "$INSTALL/app/config.json" || FAIL=1
[ -f "$INSTALL/python/AcharLegenda.exe" ] \
    && echo "ok: python/AcharLegenda.exe restaurado na migracao" \
    || { echo "FALHA: migracao sem AcharLegenda.exe do processo"; FAIL=1; }
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\CLSID\\$CLSID\\InprocServer32" /ve 2>/dev/null \
  | grep -q "AcharLegendaMenu-1.2.6.dll" \
  && echo "ok: DLL registrada e a 1.2.6" \
  || { echo "FALHA: DLL registrada nao e a 1.2.6"; FAIL=1; }
kill_wine

# Limitacao do Wine: o HKCR dele nao funde HKCU\Software\Classes
# (no Windows real funde, e o registro do produto e so HKCU, conferido
# na fase 1). Para provar a ativacao COM da DLL aqui, espelha a chave
# em HKLM apenas neste prefixo de teste.
"$WINE_BIN" reg add "HKLM\\Software\\Classes\\CLSID\\$CLSID" \
  /ve /d "Achar Legenda" /f >/dev/null 2>&1
"$WINE_BIN" reg add "HKLM\\Software\\Classes\\CLSID\\$CLSID\\InprocServer32" \
  /ve /d "$WIN_INSTALL\\app\\AcharLegendaMenu-1.2.6.dll" /f >/dev/null 2>&1
"$WINE_BIN" reg add "HKLM\\Software\\Classes\\CLSID\\$CLSID\\InprocServer32" \
  /v ThreadingModel /d Apartment /f >/dev/null 2>&1
kill_wine

echo "== 3) harness COM: exemplo do Carlos (Linda) na ordem nova =="
timeout 180 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_LINDA" -1 > "$LOG" 2>&1
HARNESS_RC=$?
cat "$LOG"
echo "harness Linda rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
grep -q "Linda" "$LOG" || { echo "FALHA: caixinha sem legendas da Linda"; FAIL=1; }
if grep -q "CACHE ANTIGO FALSO" "$LOG"; then
    echo "FALHA: reaproveitou cache antigo da v1.2.5"; FAIL=1
else
    echo "ok: cache antigo ignorado"
fi
ls "$INSTALL/cache"/submenu-v7-*.json >/dev/null 2>&1 \
    && echo "ok: cache v7 gravado" || { echo "FALHA: sem cache v7"; FAIL=1; }
grep -l '"version": "1.2.6"' "$INSTALL/cache"/submenu-v7-*.json >/dev/null 2>&1 \
    || grep -l '"version":"1.2.6"' "$INSTALL/cache"/submenu-v7-*.json >/dev/null 2>&1 \
    || { echo "FALHA: cache v7 sem versao 1.2.6"; FAIL=1; }
# Linda de amostra tem 0 bytes: log simples, sem erro na cara.
grep -h "pequeno demais para a impressão digital" \
    "$INSTALL/cache"/submenu-v7-*.json >/dev/null 2>&1 \
    && echo "ok: log de arquivo pequeno demais (sem hash)" \
    || { echo "FALHA: sem log de arquivo pequeno"; FAIL=1; }
kill_wine

echo "== 4) harness COM Sunny: logo + caixinha + invocar legenda =="
rm -f "$SRT"
timeout 180 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_SAMPLE" 0 "$WIN_SRT" >> "$LOG" 2>&1
HARNESS_RC=$?
tail -n 30 "$LOG"
echo "harness Sunny rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
if [ -f "$SRT" ]; then
    echo "SRT via submenu: OK ($(stat -c%s "$SRT") bytes, $(grep -c -- '-->' "$SRT") timestamps)"
else
    echo "SRT via submenu: FALHOU"; FAIL=1
fi
kill_wine

# Sunny com 256KiB: a consulta por impressao digital rodou de
# verdade e o log dela esta no cache (reconheceu ou nao, sem erro
# na cara; a chave de teste falsa pode gerar "nao consegui conferir").
grep -h "Impressão digital:" "$INSTALL/cache"/submenu-v7-*.json \
    >/dev/null 2>&1 \
    && echo "ok: log da impressao digital no cache do Sunny" \
    || { echo "FALHA: sem log da impressao digital"; FAIL=1; }

echo "== 5) caixinha de novo (cache v7) =="
timeout 60 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_SAMPLE" -1 >> "$LOG" 2>&1
HARNESS_RC=$?
tail -n 20 "$LOG"
echo "harness cache rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
kill_wine

echo "== 6) janela completa abre e fica aberta =="
"$WINE_BIN" "$WIN_INSTALL\\python\\AcharLegenda.exe" \
    "$WIN_INSTALL\\app\\app.py" --gui >/tmp/achar-wine-gui.log 2>&1 &
sleep 10
if app_running; then
    echo "ok: janela completa continua aberta"
else
    echo "FALHA: janela completa fechou sozinha"; FAIL=1
fi
echo "-- processo rodando (ps) --"
ps -eo args | grep -i "AcharLegenda" | grep -v grep | head -n 5
ps -eo args | grep -iE "python\\\\AcharLegenda\.exe.*app\.py.*--gui" \
    | grep -v grep >/dev/null \
    && echo "ok: processo e python/AcharLegenda.exe (nao pythonw)" \
    || { echo "FALHA: processo da janela nao e o AcharLegenda.exe"; FAIL=1; }
echo "-- tasklist do Wine (nome da imagem) --"
timeout 30 "$WINE_BIN" tasklist 2>/dev/null | grep -iE "achar|python" \
    || echo "(tasklist do Wine nao listou; vale o ps + recursos do PE)"
ffmpeg -y -loglevel error -f x11grab -video_size 1280x900 \
    -i :99+0,0 -frames:v 1 "$SHOT" && echo "screenshot: $SHOT"
kill_wine

echo "== 7) remover e instalar de novo =="
"$WINE_BIN" "$WIN_INSTALL\\python\\python.exe" \
    "$WIN_INSTALL\\app\\app.py" --remove-menu >/dev/null 2>&1
echo -n "menu-status apos remover: "
"$WINE_BIN" "$WIN_INSTALL\\python\\python.exe" \
    "$WIN_INSTALL\\app\\app.py" --menu-status 2>/dev/null
echo -n "install-menu: "
"$WINE_BIN" "$WIN_INSTALL\\python\\python.exe" \
    "$WIN_INSTALL\\app\\app.py" --install-menu 2>/dev/null
echo -n "menu-status apos instalar: "
"$WINE_BIN" "$WIN_INSTALL\\python\\python.exe" \
    "$WIN_INSTALL\\app\\app.py" --menu-status 2>/dev/null
kill_wine

echo "== 8) renomeado bloqueado: reserva pythonw abre tudo =="
# Simula o erro do Carlos: python/AcharLegenda.exe existe mas o
# Windows nao consegue abrir (antivirus/corrompido). Marcador de
# versao continua 1.2.6, entao o lancador NAO reextrai: tem que
# cair para o pythonw.exe sozinho, sem mostrar o erro.
printf 'MZ arquivo bloqueado pelo antivirus simulado' > "$INSTALL/python/AcharLegenda.exe"
kill_wine
TEMPO=$(run_exe_install_close 120) || FAIL=1
echo "exe com renomeado bloqueado fechou sozinho em: ${TEMPO}s"
echo -n "menu-status apos reserva: "
"$WINE_BIN" "$WIN_INSTALL\\python\\python.exe" \
    "$WIN_INSTALL\\app\\app.py" --menu-status 2>/dev/null
# Caixinha tambem: limpa o cache do Sunny e invoca legenda; o
# helper tem que nascer pelo pythonw.exe (DLL com reserva).
rm -f "$INSTALL/cache"/submenu-v7-*.json "$SRT"
timeout 180 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_SAMPLE" 0 "$WIN_SRT" >> "$LOG" 2>&1
HARNESS_RC=$?
tail -n 20 "$LOG"
echo "harness reserva rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
if [ -f "$SRT" ]; then
    echo "SRT via reserva: OK ($(stat -c%s "$SRT") bytes, $(grep -c -- '-->' "$SRT") timestamps)"
else
    echo "SRT via reserva: FALHOU"; FAIL=1
fi
kill_wine

echo "teste Wine encerrado (FAIL=$FAIL)"
exit $FAIL
