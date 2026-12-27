#!/bin/bash
# Teste E2E no Wine, sem usar o PC do Carlos (v1.3.7 Achar Legenda):
# 1) copia limpa: abrir AcharLegenda.exe sem argumentos instala o
#    submenu, mostra o avisinho e FECHA SOZINHO (medido);
# 2) migracoes simuladas da v1.2.8 e da v1.2.9 (DLL antiga
#    registrada, config com chave, cache de ERRO e o executavel
#    remendado python/AcharLegenda.exe): abrir o novo exe
#    atualiza, LIMPA caches e remendado, fecha e preserva config;
# 3) harness COM com o exemplo do Carlos (Linda.Linda.Linda...):
#    caixinha lista na ordem nova, sem reaproveitar o cache antigo;
# 4) harness COM Sunny Dancer invoca uma legenda: .srt baixado ao
#    lado do video (continua funcionando apos fechar);
# 5) caixinha de novo vem do cache v17 (rapida);
# 6) janela completa (--gui pelo pythonw.exe original) abre e
#    FICA aberta ate fechar;
# 7) remover/instalar o submenu pelos modos do app;
# 8) sem executavel remendado (v1.3.0, menos suspeito pro
#    Defender): nada de python/AcharLegenda.exe nem python.exe
#    na instalacao; submenu e pasta rodam pelo pythonw original;
# 9) extrair legenda embutida: item da DLL logo abaixo do
#    "Achar legenda", com setinha listando as faixas (PT
#    primeiro); harness escolhe uma faixa e ela e extraida.
#    So no .mkv (nao no .mp4); migracao da v1.3.2 remove o item
#    estatico que caia longe no menu;
# 11) janela completa baixa e o Fechar do pop-up fecha o app.
# 10) pasta/temporada: item registrado na pasta, janelinha lista
#    pasta+subpastas (quem ja tem legenda desmarcado), lote real
#    baixa os marcados e mostra o resuminho.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WINE_DIR="$HOME/workspace/baixador-app/exe-build/wine-portable/bin"
WINE_BIN="$WINE_DIR/wine"
ZIG="$HOME/workspace/baixador-app/exe-build/tools/ziglang/zig"
EXE="${EXE:-$HOME/workspace/your_files/AcharLegenda.exe}"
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
SHOT="/tmp/AcharLegenda-v1.3.7-gui.png"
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
    ps -eo args 2>/dev/null | grep -iE "AcharLegenda|app\.py|pythonw\.exe" \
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
[ "$(cat "$INSTALL/.versao" 2>/dev/null)" = "1.3.7" ] || FAIL=1
ls "$INSTALL/app" | grep -i dll || { echo "DLL NAO encontrada"; FAIL=1; }
[ ! -e "$INSTALL/python/AcharLegenda.exe" ] \
    && echo "ok: sem executavel remendado na instalacao limpa" \
    || { echo "FALHA: python/AcharLegenda.exe presente"; FAIL=1; }
[ ! -e "$INSTALL/python/python.exe" ] \
    && echo "ok: sem python.exe de console" \
    || { echo "FALHA: python/python.exe presente"; FAIL=1; }
ls -l "$INSTALL/python/pythonw.exe" || { echo "FALHA: sem pythonw.exe original"; FAIL=1; }
echo "-- registro do submenu (.mkv) --"
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shellex\\ContextMenuHandlers\\AcharLegenda" 2>/dev/null || FAIL=1
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\CLSID\\$CLSID" /ve 2>/dev/null
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\CLSID\\$CLSID\\InprocServer32" /s 2>/dev/null
echo "-- registro do item da pasta --"
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\Directory\\shell\\AcharLegenda" /s 2>/dev/null \
  | tee /tmp/achar-pasta-reg.txt
grep -q -- "--pasta" /tmp/achar-pasta-reg.txt \
  && echo "ok: item da pasta com --pasta" \
  || { echo "FALHA: sem item da pasta"; FAIL=1; }
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\Directory\\Background\\shell\\AcharLegenda\\command" \
  /ve 2>/dev/null | grep -q -- "--pasta" \
  && echo "ok: item no fundo da pasta aberta" \
  || { echo "FALHA: sem item no fundo da pasta"; FAIL=1; }
echo "-- item extrair: sem estatico, quem mostra e a DLL --"
# Desde a v1.3.3 o "Extrair legenda embutida" sai da DLL, logo
# abaixo do "Achar legenda" e com setinha das faixas. O item
# estatico da v1.3.2 (que caia longe) nao pode existir.
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\AcharLegendaExtrair" \
  >/dev/null 2>&1; then
    echo "FALHA: item estatico extrair presente (cairia longe)"; FAIL=1
else
    echo "ok: sem item estatico extrair no .mkv (vai pela DLL)"
fi
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mp4\\shell\\AcharLegendaExtrair" \
  >/dev/null 2>&1; then
    echo "FALHA: item extrair apareceu no .mp4"; FAIL=1
else
    echo "ok: item extrair NAO aparece no .mp4 (so MKV)"
fi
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
"$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --menu-status 2>/dev/null
kill_wine

echo "== 2) migracao simulada da v1.2.8 =="
# Estado v1.2.8: DLL 1.2.8 registrada, config com chave, marcador
# de versao antigo e cache v9 de ERRO (o defeito do print do
# Carlos). Atualizar tem que limpar esse cache.
"$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --remove-menu >/dev/null 2>&1
"$WINE_BIN" reg add \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shellex\\ContextMenuHandlers\\AcharLegenda" \
  /ve /d "$CLSID" /f >/dev/null 2>&1
"$WINE_BIN" reg add \
  "HKCU\\Software\\Classes\\CLSID\\$CLSID\\InprocServer32" \
  /ve /d "$WIN_INSTALL\\app\\AcharLegendaMenu-1.2.8.dll" /f >/dev/null 2>&1
mkdir -p "$INSTALL/cache" "$INSTALL/python/Lib/venv/scripts/nt"
printf 'MZ remendado antigo' > "$INSTALL/python/AcharLegenda.exe"
printf 'MZ console antigo' > "$INSTALL/python/python.exe"
printf 'MZ venv antigo' > "$INSTALL/python/Lib/venv/scripts/nt/python.exe"
printf 'MZ venvw antigo' > "$INSTALL/python/Lib/venv/scripts/nt/pythonw.exe"
OLD_CACHE=$(python3 -c '
import sys
key=(sys.argv[1]+"|pt-BR|cache-v9").encode()
h=0xCBF29CE484222325
for b in key:
    h ^= b; h=(h*0x100000001B3)&0xFFFFFFFFFFFFFFFF
print("submenu-v9-%016x.json"%h)' "$WIN_LINDA")
printf '{"version":"1.2.8","video":"%s","status":"error","items":[]}' "$WIN_LINDA" > "$INSTALL/cache/$OLD_CACHE"
echo "cache antigo plantado: $OLD_CACHE"
printf '{"menu_installed": true, "opensubtitles_key": "chave-de-teste"}' \
    > "$INSTALL/app/config.json"
printf '1.2.8' > "$INSTALL/.versao"
"$WINE_BIN" reg add \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\AcharLegendaExtrair" \
  /ve /d "Extrair legenda embutida" /f >/dev/null 2>&1
"$WINE_BIN" reg add \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\AcharLegendaExtrair\\command" \
  /ve /d "pythonw app.py --extrair %1" /f >/dev/null 2>&1
kill_wine
TEMPO=$(run_exe_install_close 120) || FAIL=1
echo "exe da migracao fechou sozinho em: ${TEMPO}s"
echo "versao apos migrar: $(cat "$INSTALL/.versao" 2>/dev/null)"
echo -n "menu-status apos migrar: "
"$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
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
if [ -f "$INSTALL/cache/$OLD_CACHE" ]; then
    echo "FALHA: cache de erro da v1.2.8 nao foi limpo na atualizacao"; FAIL=1
else
    echo "ok: atualizar limpou o cache de erro da v1.2.8"
fi
echo "config preservada: $(cat "$INSTALL/app/config.json")"
grep -q "chave-de-teste" "$INSTALL/app/config.json" || FAIL=1
[ ! -e "$INSTALL/python/AcharLegenda.exe" ] && [ ! -e "$INSTALL/python/python.exe" ] \
    && [ ! -e "$INSTALL/python/Lib/venv/scripts/nt/python.exe" ] \
    && echo "ok: migracao apagou remendado/console/venv antigos" \
    || { echo "FALHA: executavel antigo continuou apos migracao"; FAIL=1; }
[ "$(cat "$INSTALL/.versao" 2>/dev/null)" = "1.3.7" ] || FAIL=1
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\CLSID\\$CLSID\\InprocServer32" /ve 2>/dev/null \
  | grep -q "AcharLegendaMenu-1.3.7.dll" \
  && echo "ok: DLL registrada e a 1.3.7" \
  || { echo "FALHA: DLL registrada nao e a 1.3.7"; FAIL=1; }
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\Directory\\shell\\AcharLegenda\\command" \
  /ve 2>/dev/null | grep -q -- "--pasta" \
  && echo "ok: migracao completou com o item da pasta" \
  || { echo "FALHA: migracao sem item da pasta"; FAIL=1; }
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\AcharLegendaExtrair" \
  >/dev/null 2>&1; then
    echo "FALHA: item estatico extrair continuou apos migracao"; FAIL=1
else
    echo "ok: migracao removeu o item estatico extrair (longe)"
fi
kill_wine

# Limitacao do Wine: o HKCR dele nao funde HKCU\Software\Classes
# (no Windows real funde, e o registro do produto e so HKCU, conferido
# na fase 1). Para provar a ativacao COM da DLL aqui, espelha a chave
# em HKLM apenas neste prefixo de teste.
"$WINE_BIN" reg add "HKLM\\Software\\Classes\\CLSID\\$CLSID" \
  /ve /d "Achar Legenda" /f >/dev/null 2>&1
"$WINE_BIN" reg add "HKLM\\Software\\Classes\\CLSID\\$CLSID\\InprocServer32" \
  /ve /d "$WIN_INSTALL\\app\\AcharLegendaMenu-1.3.7.dll" /f >/dev/null 2>&1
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
    echo "FALHA: reaproveitou cache antigo da v1.2.8"; FAIL=1
else
    echo "ok: cache antigo ignorado"
fi
ls "$INSTALL/cache"/submenu-v17-*.json >/dev/null 2>&1 \
    && echo "ok: cache v17 gravado" || { echo "FALHA: sem cache v17"; FAIL=1; }
grep -l '"version": "1.3.7"' "$INSTALL/cache"/submenu-v17-*.json >/dev/null 2>&1 \
    || grep -l '"version":"1.3.7"' "$INSTALL/cache"/submenu-v17-*.json >/dev/null 2>&1 \
    || { echo "FALHA: cache v17 sem versao 1.3.7"; FAIL=1; }
# Linda de amostra tem 0 bytes: log simples, sem erro na cara.
grep -h "pequeno demais para a impressão digital" \
    "$INSTALL/cache"/submenu-v17-*.json >/dev/null 2>&1 \
    && echo "ok: log de arquivo pequeno demais (sem hash)" \
    || { echo "FALHA: sem log de arquivo pequeno"; FAIL=1; }
kill_wine

echo "== 3b) harness COM: caso do print (STREET FIGHTER - S01 E01) =="
SF_DIR="/tmp/achar-street-fighter"
mkdir -p "$SF_DIR"
SF="$SF_DIR/STREET FIGHTER - S01 E01 - The Adventure Begins (480p - BluRay).mkv"
truncate -s 262144 "$SF"
SF_SRT="${SF%.mkv}.srt"
rm -f "$SF_SRT"
WIN_SF="Z:${SF//\//\\}"
WIN_SF_SRT="Z:${SF_SRT//\//\\}"
# Cenario do print do Carlos: erro FRESCO gravado no cache atual.
# Abrir a caixinha tem que buscar de novo, nao mostrar o erro velho.
SF_CACHE=$(python3 -c '
import sys
key=(sys.argv[1]+"|pt-BR|cache-v17").encode()
h=0xCBF29CE484222325
for b in key:
    h ^= b; h=(h*0x100000001B3)&0xFFFFFFFFFFFFFFFF
print("submenu-v17-%016x.json"%h)' "$WIN_SF")
mkdir -p "$INSTALL/cache"
printf '{"version":"1.3.7","video":"%s","status":"error","items":[]}' "$WIN_SF" > "$INSTALL/cache/$SF_CACHE"
echo "cache de erro fresco plantado: $SF_CACHE"
timeout 180 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_SF" 0 "$WIN_SF_SRT" >> "$LOG" 2>&1
HARNESS_RC=$?
tail -n 25 "$LOG"
echo "harness Street Fighter rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
grep -q "Street Fighter TAS" "$LOG" \
    && echo "ok: caixinha achou pelo nome (TAS 1x01 no topo)" \
    || { echo "FALHA: caixinha sem a legenda do Street Fighter"; FAIL=1; }
if tail -n 25 "$LOG" | grep -q "Não consegui buscar agora"; then
    echo "FALHA: caixinha mostrou 'Nao consegui buscar agora'"; FAIL=1
fi
if [ -f "$SF_SRT" ]; then
    echo "SRT Street Fighter: OK ($(stat -c%s "$SF_SRT") bytes, $(grep -c -- '-->' "$SF_SRT") timestamps)"
else
    echo "SRT Street Fighter: FALHOU"; FAIL=1
fi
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
grep -h "Impressão digital:" "$INSTALL/cache"/submenu-v17-*.json \
    >/dev/null 2>&1 \
    && echo "ok: log da impressao digital no cache do Sunny" \
    || { echo "FALHA: sem log da impressao digital"; FAIL=1; }

echo "== 5) caixinha de novo (cache v17) =="
timeout 60 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_SAMPLE" -1 >> "$LOG" 2>&1
HARNESS_RC=$?
tail -n 20 "$LOG"
echo "harness cache rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
kill_wine

echo "== 6) janela completa: PT-BR primeiro, ingles no fim =="
rm -f /tmp/achar-gui-resultado.json
ACHAR_LEGENDA_GUI_RESULT="Z:\\tmp\\achar-gui-resultado.json" \
    "$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --gui "$WIN_SF" \
    >/tmp/achar-wine-gui.log 2>&1 &
for i in $(seq 1 60); do
    [ -f /tmp/achar-gui-resultado.json ] && break
    sleep 2
done
sleep 3
cat /tmp/achar-gui-resultado.json 2>/dev/null || echo "SEM RESULTADO DA JANELA"
python3 - <<'PYEOF' || FAIL=1
import json
r = json.load(open("/tmp/achar-gui-resultado.json"))
langs = r["langs"]
pt = langs.count("pt-BR"); en = langs.count("en")
print("janela completa: PT=%d EN=%d status=%s" % (pt, en, r["status"]))
assert pt > 0 and en > 0, langs
assert langs == sorted(langs, key=lambda x: 0 if x == "pt-BR" else 1), langs
rows = r["rows"]
sep = [i for i, row in enumerate(rows)
       if row["iid"] == "separador-ingles"]
assert len(sep) == 1, rows
assert sep[0] == pt, (sep, pt)
assert "Em inglês" in rows[sep[0]]["values"][0], rows[sep[0]]
assert all(row["values"][1] == "Português (Brasil)"
           for row in rows[:pt]), rows[:pt]
assert all(row["values"][1] == "English"
           for row in rows[sep[0] + 1:]), rows[sep[0] + 1:]
print("ok: janela completa PT primeiro, separador, ingles no fim")
PYEOF
if app_running; then
    echo "ok: janela completa continua aberta"
else
    echo "FALHA: janela completa fechou sozinha"; FAIL=1
fi
echo "-- processo rodando (ps) --"
ps -eo args | grep -i "AcharLegenda" | grep -v grep | head -n 5
ps -eo args | grep -iE "pythonw\.exe.*app\.py.*--gui" \
    | grep -v grep >/dev/null \
    && echo "ok: processo da janela e o pythonw.exe original" \
    || { echo "FALHA: processo da janela nao e o pythonw.exe"; FAIL=1; }
echo "-- tasklist do Wine (nome da imagem) --"
timeout 30 "$WINE_BIN" tasklist 2>/dev/null | grep -iE "achar|python" \
    || echo "(tasklist do Wine nao listou; vale o ps + recursos do PE)"
ffmpeg -y -loglevel error -f x11grab -video_size 1280x900 \
    -i :99+0,0 -frames:v 1 "$SHOT" && echo "screenshot: $SHOT"
kill_wine


echo "== 6c) janela completa: Fechar do pop-up fecha o app =="
# Pedido do Carlos: baixando pelo Achar Legenda completo, o
# botao Fechar do pop-up "Legenda pronta!" fecha o aplicativo
# inteiro, nao so o pop-up. O gancho clica no Fechar de verdade.
rm -f "$SF_SRT"
ACHAR_LEGENDA_AUTO_DOWNLOAD=1 \
ACHAR_LEGENDA_POPUP_FECHAR=1 \
ACHAR_LEGENDA_POPUP_FECHAR_MS=6000 \
    "$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --gui "$WIN_SF" \
    >/tmp/achar-wine-gui-fechar.log 2>&1 &
GUI_FECHAR_PID=$!
for i in $(seq 1 90); do
    [ -f "$SF_SRT" ] && break
    sleep 2
done
sleep 2
ffmpeg -y -loglevel error -f x11grab -video_size 1280x900 \
    -i :99+0,0 -frames:v 1 "/tmp/AcharLegenda-v1.3.7-popup.png" \
    && echo "screenshot popup: /tmp/AcharLegenda-v1.3.7-popup.png"
for i in $(seq 1 30); do
    app_running || break
    sleep 1
done
if app_running; then
    echo "FALHA: Fechar do pop-up nao fechou o aplicativo"; FAIL=1
    kill_wine
else
    echo "ok: Fechar do pop-up fechou o aplicativo inteiro"
fi
wait $GUI_FECHAR_PID 2>/dev/null
if [ -f "$SF_SRT" ]; then
    echo "SRT janela completa: OK ($(stat -c%s "$SF_SRT") bytes, $(grep -c -- '-->' "$SF_SRT") timestamps)"
else
    echo "FALHA: janela completa nao baixou a legenda"; FAIL=1
fi

echo "== 6b) pasta/temporada: janelinha + lote real =="
PASTA_DIR="/tmp/achar-pasta-wine"
rm -rf "$PASTA_DIR"
mkdir -p "$PASTA_DIR/Temporada 1" "$PASTA_DIR/Temporada 2"
for ep in "Temporada 1/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.mkv" \
          "Temporada 1/Breaking.Bad.S01E02.720p.BluRay.x264-REWARD.mkv" \
          "Temporada 1/Breaking.Bad.S01E03.720p.BluRay.x264-REWARD.mkv" \
          "Temporada 2/Breaking.Bad.S02E01.720p.BluRay.x264-REWARD.mkv" \
          "Filme.Totalmente.Inexistente.2099.1080p.WEB-DL.x264.mkv"; do
    truncate -s 262144 "$PASTA_DIR/$ep"
done
printf '1\n00:00:01,000 --> 00:00:02,000\nLEGENDA QUE JA EXISTIA\n' \
    > "$PASTA_DIR/Temporada 1/Breaking.Bad.S01E02.720p.BluRay.x264-REWARD.srt"
WIN_PASTA="Z:${PASTA_DIR//\//\\}"
rm -f /tmp/achar-pasta-resultado.json
ACHAR_LEGENDA_AUTO_BATCH=1 \
ACHAR_LEGENDA_BATCH_RESULT="Z:\\tmp\\achar-pasta-resultado.json" \
    "$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --pasta "$WIN_PASTA" \
    >/tmp/achar-wine-pasta.log 2>&1 &
for i in $(seq 1 90); do
    [ -f /tmp/achar-pasta-resultado.json ] && break
    sleep 2
done
sleep 3
cat /tmp/achar-pasta-resultado.json 2>/dev/null || echo "SEM RESULTADO DO LOTE"
ffmpeg -y -loglevel error -f x11grab -video_size 1280x900 \
    -i :99+0,0 -frames:v 1 \
    "/tmp/AcharLegenda-v1.3.7-pasta.png" \
    && echo "screenshot pasta: /tmp/AcharLegenda-v1.3.7-pasta.png"
python3 - <<'PYEOF' || FAIL=1
import json, os
r = json.load(open("/tmp/achar-pasta-resultado.json"))
items = {i["rel"]: i for i in r["items"]}
assert len(items) == 5, items
e02 = [i for i in r["items"] if "S01E02" in i["rel"]][0]
assert e02["has_subtitle"] and not e02["selected"], e02
assert all(i["selected"] for i in r["items"] if not i["has_subtitle"])
print("resumo do lote:", r["text"])
assert len(r["baixadas"]) == 3, r
assert len(r["sem"]) == 1 and "Inexistente" in r["sem"][0]["video"], r
for b in r["baixadas"]:
    assert b["timestamps"] > 100 and b["bytes"] > 10000, b
print("ok: lote baixou 3, 1 ficou sem, E02 desmarcado")
PYEOF
for ep in "Temporada 1/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.srt" \
          "Temporada 1/Breaking.Bad.S01E03.720p.BluRay.x264-REWARD.srt" \
          "Temporada 2/Breaking.Bad.S02E01.720p.BluRay.x264-REWARD.srt"; do
    if [ -f "$PASTA_DIR/$ep" ]; then
        echo "SRT do lote: $ep ($(stat -c%s "$PASTA_DIR/$ep") bytes, $(grep -c -- '-->' "$PASTA_DIR/$ep") timestamps)"
    else
        echo "FALHA: lote sem $ep"; FAIL=1
    fi
done
grep -q "JA EXISTIA" \
  "$PASTA_DIR/Temporada 1/Breaking.Bad.S01E02.720p.BluRay.x264-REWARD.srt" \
  && echo "ok: legenda que ja existia foi preservada" \
  || { echo "FALHA: legenda existente foi substituida"; FAIL=1; }
kill_wine

echo "== 7) remover e instalar de novo =="
"$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --remove-menu >/dev/null 2>&1
echo -n "menu-status apos remover: "
"$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --menu-status 2>/dev/null
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\Directory\\shell\\AcharLegenda" \
  >/dev/null 2>&1; then
    echo "FALHA: item da pasta continuou apos remover"; FAIL=1
else
    echo "ok: item da pasta removido junto"
fi
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\AcharLegendaExtrair" \
  >/dev/null 2>&1; then
    echo "FALHA: item extrair continuou apos remover"; FAIL=1
else
    echo "ok: item extrair removido junto"
fi
echo -n "install-menu: "
"$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --install-menu 2>/dev/null
echo -n "menu-status apos instalar: "
"$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --menu-status 2>/dev/null
"$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\Directory\\shell\\AcharLegenda\\command" \
  /ve 2>/dev/null | grep -q -- "--pasta" \
  && echo "ok: item da pasta voltou ao instalar" \
  || { echo "FALHA: item da pasta nao voltou"; FAIL=1; }
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\AcharLegendaExtrair" \
  >/dev/null 2>&1; then
    echo "FALHA: item estatico extrair voltou ao instalar"; FAIL=1
else
    echo "ok: extrair continua so pela DLL ao instalar (juntinho)"
fi
kill_wine

echo "== 8) migracao da v1.3.3: some o item longe, ficam juntinhos =="
# Estado v1.3.3 (print do Carlos): item estatico "Extrair
# legenda embutida" registrado no .mkv (longe do "Achar
# legenda"), marcador antigo e cache v14 de erro. Atualizar
# remove o estatico e a DLL passa a mostrar os dois juntinhos.
printf '1.3.3' > "$INSTALL/.versao"
"$WINE_BIN" reg add \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\AcharLegendaExtrair" \
  /ve /d "Extrair legenda embutida" /f >/dev/null 2>&1
"$WINE_BIN" reg add \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\AcharLegendaExtrair\\command" \
  /ve /d "pythonw app.py --extrair %1" /f >/dev/null 2>&1
mkdir -p "$INSTALL/cache"
printf '{"version":"1.3.3","status":"error","items":[]}' \
    > "$INSTALL/cache/submenu-v14-0000000000000000.json"
kill_wine
TEMPO=$(run_exe_install_close 120) || FAIL=1
echo "exe da migracao 1.3.3 fechou sozinho em: ${TEMPO}s"
[ "$(cat "$INSTALL/.versao" 2>/dev/null)" = "1.3.7" ] || FAIL=1
if "$WINE_BIN" reg query \
  "HKCU\\Software\\Classes\\SystemFileAssociations\\.mkv\\shell\\AcharLegendaExtrair" \
  >/dev/null 2>&1; then
    echo "FALHA: item estatico longe continuou na migracao 1.3.3"; FAIL=1
else
    echo "ok: migracao 1.3.3 removeu o item estatico longe"
fi
[ ! -e "$INSTALL/cache/submenu-v14-0000000000000000.json" ] \
    && echo "ok: migracao 1.3.3 limpou cache de erro antigo" \
    || { echo "FALHA: cache de erro da v1.3.3 continuou"; FAIL=1; }
grep -q "chave-de-teste" "$INSTALL/app/config.json" \
    && echo "ok: config/chave preservadas na migracao 1.3.3" || FAIL=1
echo -n "menu-status apos migracao 1.3.3: "
"$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --menu-status 2>/dev/null
# Caixinha: limpa o cache do Sunny e invoca legenda; o helper
# nasce pelo pythonw.exe original.
rm -f "$INSTALL/cache"/submenu-v17-*.json "$SRT"
timeout 180 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_SAMPLE" 0 "$WIN_SRT" >> "$LOG" 2>&1
HARNESS_RC=$?
tail -n 20 "$LOG"
echo "harness pos-migracao rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
if [ -f "$SRT" ]; then
    echo "SRT pos-migracao: OK ($(stat -c%s "$SRT") bytes, $(grep -c -- '-->' "$SRT") timestamps)"
else
    echo "SRT pos-migracao: FALHOU"; FAIL=1
fi
kill_wine

# Janelinha da pasta pelo pythonw.exe original.
PASTA2_DIR="/tmp/achar-pasta-134"
rm -rf "$PASTA2_DIR"
mkdir -p "$PASTA2_DIR"
cp "$SAMPLE" "$PASTA2_DIR/"
WIN_PASTA2="Z:${PASTA2_DIR//\//\\}"
rm -f /tmp/achar-pasta-134.json
ACHAR_LEGENDA_AUTO_BATCH=1 \
ACHAR_LEGENDA_BATCH_AUTOCLOSE=1 \
ACHAR_LEGENDA_BATCH_RESULT="Z:\\tmp\\achar-pasta-134.json" \
    timeout 180 "$WINE_BIN" "$WIN_INSTALL\\python\\pythonw.exe" \
    "$WIN_INSTALL\\app\\app.py" --pasta "$WIN_PASTA2" \
    >/tmp/achar-wine-pasta-reserva.log 2>&1
cat /tmp/achar-pasta-134.json 2>/dev/null || echo "SEM RESULTADO (pasta 1.3.7)"
if [ -f "$PASTA2_DIR/Sunny.Dancer.2026.720p.WEBRip.x264.AAC.srt" ]; then
    echo "SRT da pasta 1.3.7: OK ($(stat -c%s "$PASTA2_DIR/Sunny.Dancer.2026.720p.WEBRip.x264.AAC.srt") bytes, $(grep -c -- '-->' "$PASTA2_DIR/Sunny.Dancer.2026.720p.WEBRip.x264.AAC.srt") timestamps)"
else
    echo "FALHA: pasta 1.3.7 nao baixou"; FAIL=1
fi
kill_wine


echo "== 9) extrair: juntinhos, setinha de faixas, escolher faixa =="
MKV_DIR="/tmp/achar-extrair-wine"
rm -rf "$MKV_DIR"
mkdir -p "$MKV_DIR"
printf "1\n00:00:01,000 --> 00:00:03,000\nFala completa em português.\n" > "$MKV_DIR/pt.srt"
printf "1\n00:00:01,000 --> 00:00:03,000\nSó placas forçada.\n" > "$MKV_DIR/forcada.srt"
printf "1\n00:00:01,000 --> 00:00:03,000\nEnglish chosen line.\n" > "$MKV_DIR/en.srt"
# Nome buscavel para a caixinha de busca abrir rapido no harness.
ffmpeg -y -loglevel error -f lavfi -i color=black:s=160x120:r=5:d=5 \
    -i "$MKV_DIR/pt.srt" -i "$MKV_DIR/forcada.srt" -i "$MKV_DIR/en.srt" \
    -map 0:v -map 1:s -map 2:s -map 3:s \
    -c:v mpeg4 -c:s srt \
    -metadata:s:s:0 language=por \
    -metadata:s:s:0 title="Português (Brasil)" \
    -metadata:s:s:1 language=por \
    -metadata:s:s:1 title="Português (forçada)" \
    -disposition:s:1 forced \
    -metadata:s:s:2 language=eng \
    -metadata:s:s:2 title="English" \
    "$MKV_DIR/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.mkv" || FAIL=1
# Engorda pra impressao digital rodar (hash le comeco/fim).
truncate -s 262144 "$MKV_DIR/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.mkv"
WIN_MKV="Z:${MKV_DIR//\//\\}\\Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.mkv"
WIN_MKV_SRT="Z:${MKV_DIR//\//\\}\\Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.srt"
rm -f "$MKV_DIR/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.srt"
# Faixas na ordem: 0 PT completa, 1 PT forcada, 2 Ingles.
# Invoca a faixa 2 (ingles) de proposito: prova que extrai a
# ESCOLHIDA, nao so a melhor em portugues. 100+2 no harness.
timeout 180 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_MKV" 102 "$WIN_MKV_SRT" >> "$LOG" 2>&1
HARNESS_RC=$?
tail -n 40 "$LOG"
echo "harness faixas rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
grep -q "logo abaixo 'Extrair legenda embutida'" "$LOG" \
    && echo "ok: itens juntinhos no menu (ordem provada)" \
    || { echo "FALHA: itens nao ficaram juntinhos"; FAIL=1; }
grep -q "Português (Brasil) — Completa" "$LOG" \
    && grep -q "Português — Forçada" "$LOG" \
    && grep -q "Inglês" "$LOG" \
    && echo "ok: caixinha lista faixas PT primeiro com rotulos" \
    || { echo "FALHA: caixinha de faixas sem rotulos certos"; FAIL=1; }
sleep 2
ffmpeg -y -loglevel error -f x11grab -video_size 1280x900 \
    -i :99+0,0 -frames:v 1 "/tmp/AcharLegenda-v1.3.7-extrair.png" \
    && echo "screenshot extrair: /tmp/AcharLegenda-v1.3.7-extrair.png"
if [ -f "$MKV_DIR/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.srt" ]; then
    echo "SRT da faixa escolhida: OK ($(stat -c%s "$MKV_DIR/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.srt") bytes, $(grep -c -- '-->' "$MKV_DIR/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.srt") timestamps)"
    grep -q "English chosen line" \
        "$MKV_DIR/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.srt" \
        && echo "ok: extraiu a faixa em ingles escolhida" \
        || { echo "FALHA: extraiu faixa errada"; FAIL=1; }
else
    echo "FALHA: .srt da faixa escolhida nao apareceu"; FAIL=1
fi
ls "$INSTALL/cache"/faixas-v17-*.json >/dev/null 2>&1 \
    && echo "ok: cache de faixas v17 gravado" \
    || { echo "FALHA: sem cache de faixas v17"; FAIL=1; }
# v1.3.7: helper grava tambem nos nomes das versoes recentes,
# para a DLL antiga ainda carregada no Explorer achar o cache.
ls "$INSTALL/cache"/faixas-v16-*.json >/dev/null 2>&1 \
    && echo "ok: cache de faixas tambem no nome v16 (DLL antiga)" \
    || { echo "FALHA: sem cache de faixas v16"; FAIL=1; }
[ -f "$INSTALL/diagnostico.txt" ] \
    && grep -q "faixas" "$INSTALL/diagnostico.txt" \
    && echo "ok: diagnostico.txt registrado" \
    || { echo "FALHA: sem diagnostico.txt"; FAIL=1; }
kill_wine

echo "== 9b) MKV sem legenda embutida: aviso claro na caixinha =="
ffmpeg -y -loglevel error -f lavfi -i color=black:s=160x120:r=5:d=5 \
    -c:v mpeg4 "$MKV_DIR/Breaking.Bad.S01E02.720p.BluRay.x264-REWARD.mkv" || FAIL=1
truncate -s 262144 "$MKV_DIR/Breaking.Bad.S01E02.720p.BluRay.x264-REWARD.mkv"
WIN_SEM="Z:${MKV_DIR//\//\\}\\Breaking.Bad.S01E02.720p.BluRay.x264-REWARD.mkv"
timeout 180 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_SEM" -1 >> "$LOG" 2>&1
HARNESS_RC=$?
tail -n 25 "$LOG"
echo "harness sem-legenda rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
grep -q "Nenhuma legenda embutida neste MKV" "$LOG" \
    && grep -q "Buscar na internet" "$LOG" \
    && echo "ok: sem legenda embutida avisa e oferece buscar" \
    || { echo "FALHA: aviso de sem legenda embutida"; FAIL=1; }
kill_wine

echo "== 9c) MP4: sem item extrair =="
MP4="$MKV_DIR/Breaking.Bad.S01E01.720p.BluRay.x264-REWARD.mp4"
truncate -s 262144 "$MP4"
WIN_MP4="Z:${MP4//\//\\}"
timeout 180 "$WINE_BIN" "$ROOT/build/menu_harness.exe" \
    "$WIN_MP4" -1 >> "$LOG" 2>&1
HARNESS_RC=$?
tail -n 20 "$LOG"
echo "harness mp4 rc=$HARNESS_RC"
[ $HARNESS_RC -ne 0 ] && FAIL=1
grep -q "sem item extrair fora do .mkv" "$LOG" \
    && echo "ok: mp4 sem item extrair (so MKV)" \
    || { echo "FALHA: mp4 com item extrair"; FAIL=1; }
kill_wine


echo "teste Wine encerrado (FAIL=$FAIL)"
exit $FAIL
