"""Achar Legenda v1.3.7 — janela, pasta/temporada, submenu e download.

Windows: submenu no Explorer. Linux: mesmo núcleo e mesma janela,
com botão direito via Nautilus (Scripts), Dolphin (service menus)
e Thunar (ações personalizadas) — sem caixinha dentro do
gerenciador: clicar abre a janela já buscando.
"""
import json
import os
import subprocess
import sys
import threading
import webbrowser

IS_WINDOWS = sys.platform.startswith("win")
IS_LINUX = sys.platform.startswith("linux")

# No executável único do Linux (PyInstaller), os arquivos do app
# (ícone etc.) ficam na pasta temporária _MEIPASS.
APP_DIR = getattr(sys, "_MEIPASS", None) or os.path.dirname(
    os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)
import legendas_core as core

INSTALL_DIR = os.path.dirname(APP_DIR)
ICON_ICO = os.path.join(APP_DIR, "icon.ico")
ICON_PNG = os.path.join(APP_DIR, "icon.png")
MENU_DLL = os.path.join(APP_DIR, core.MENU_DLL_NAME)
if IS_LINUX:
    # Pastas do usuário no padrão XDG: config/chaves separadas do
    # cache, nada dentro da pasta do programa.
    _config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config")
    _cache_home = os.environ.get("XDG_CACHE_HOME") or os.path.join(
        os.path.expanduser("~"), ".cache")
    CONFIG_PATH = os.path.join(_config_home, "achar-legenda",
                               "config.json")
    CACHE_DIR = os.path.join(_cache_home, "achar-legenda")
else:
    CONFIG_PATH = os.path.join(APP_DIR, "config.json")
    CACHE_DIR = os.path.join(INSTALL_DIR, "cache")


def open_folder_path(folder):
    """Abre a pasta no gerenciador de arquivos do sistema."""
    try:
        if IS_WINDOWS:
            os.startfile(folder)
            return
        subprocess.Popen(["xdg-open", folder],
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        return
    except Exception:
        pass
    import urllib.parse
    webbrowser.open("file://" + urllib.parse.quote(folder))


def set_window_icon(root):
    try:
        if IS_WINDOWS and os.path.isfile(ICON_ICO):
            root.iconbitmap(ICON_ICO)
        elif os.path.isfile(ICON_PNG):
            import tkinter as tk
            root._icon_img = tk.PhotoImage(file=ICON_PNG)
            root.iconphoto(True, root._icon_img)
    except Exception:
        pass


def popup_close_action(from_full_window=False):
    """Destino do botão Fechar do pop-up de conclusão.

    Da janela completa, Fechar encerra o aplicativo inteiro (pedido
    do Carlos). Dos caminhos avulsos (caixinha, extrair, pasta
    aberta sozinha), fecha só o pop-up/janelinha daquele caminho.
    """
    return "app" if from_full_window else "popup"


def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def process_exe_path():
    # Sempre o pythonw.exe original do Python embutido (sem remendo:
    # a cópia renomeada das versões antigas virou gatilho de
    # antivírus e foi removida na v1.3.0).
    candidate = core.process_exe_path(INSTALL_DIR)
    if os.path.isfile(candidate):
        return candidate
    return sys.executable


def install_menu_with_fallback():
    """Instala o submenu; se falhar, mantém/restaura o item simples.

    Retorna "submenu" ou "simples". Nunca deixa o usuário sem botão:
    se nem o item simples der, levanta a exceção dele.
    """
    cfg = load_config()
    # Atualizar/instalar apaga os caches da caixinha: resultado
    # (ou erro) da versão anterior nunca fica preso no submenu.
    # Config e chaves não são tocadas.
    core.clear_submenu_cache(CACHE_DIR)
    # Atualizar também tira da pasta os executáveis que as versões
    # antigas deixavam (interpretador remendado etc.).
    core.cleanup_legacy_files(INSTALL_DIR)
    try:
        core.install_submenu(MENU_DLL, process_exe_path(),
                             os.path.join(APP_DIR, "app.py"), ICON_ICO)
        mode = "submenu"
    except Exception as submenu_error:
        try:
            core.remove_submenu()
        except Exception:
            pass
        core.install_context_menu(process_exe_path(),
                                  os.path.join(APP_DIR, "app.py"),
                                  ICON_ICO)
        mode = "simples"
        cfg["menu_fallback_reason"] = str(submenu_error)[:200]
    cfg["menu_installed"] = True
    cfg["menu_removed"] = False
    cfg["menu_mode"] = mode
    cfg["menu_version"] = core.VERSION
    save_config(cfg)
    return mode


def remove_menu_everything():
    core.remove_all_context_menus()
    cfg = load_config()
    cfg["menu_installed"] = False
    cfg["menu_removed"] = True
    cfg["menu_mode"] = None
    cfg["menu_version"] = core.VERSION
    save_config(cfg)


# --------------------------------------------------------- Linux -----
# Não existe um botão direito único no Linux. Cada gerenciador tem
# o seu jeito, e instalamos nos três principais, só na pasta do
# usuário (sem sudo):
# - Nautilus (GNOME/Ubuntu): scripts em
#   ~/.local/share/nautilus/scripts/ (botão direito → Scripts).
# - Dolphin (KDE): service menus .desktop em
#   ~/.local/share/kio/servicemenus/ (o de extrair só aparece em
#   MKV, pelo MimeType).
# - Thunar (XFCE): ações personalizadas em
#   ~/.config/Thunar/uca.xml (extrair só *.mkv, pelo padrão).
# Sem caixinha dentro do gerenciador: clicar abre a janela do app
# já buscando (ou a janelinha de faixas/pasta).

def _linux_home():
    return os.path.expanduser("~")


def _linux_data_home():
    return os.environ.get("XDG_DATA_HOME") or os.path.join(
        _linux_home(), ".local", "share")


def _linux_config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        _linux_home(), ".config")


def linux_self_command():
    """Comando que os menus chamam: o executável único, ou
    python3 + app.py na versão em pasta."""
    override = os.environ.get("ACHAR_LEGENDA_LINUX_CMD")
    if override:
        import shlex
        return shlex.split(override)
    if getattr(sys, "frozen", False):
        return [os.path.abspath(sys.executable)]
    return [sys.executable,
            os.path.join(APP_DIR, "app.py")]


def _desktop_exec(command, args):
    """Exec= de .desktop: aspas nos pedaços com espaço."""
    parts = []
    for part in list(command) + list(args):
        if part == "%f":
            parts.append("%f")
        elif any(c in part for c in ' \t"\'\\$`'):
            parts.append('"%s"' % part.replace("\\", "\\\\")
                         .replace('"', '\\"').replace("$", "\\$")
                         .replace("`", "\\`"))
        else:
            parts.append(part)
    return " ".join(parts)


def _nautilus_script(command, extra_args):
    # O Nautilus passa os caminhos completos na variável de
    # ambiente (um por linha) e os nomes como argumentos. Script
    # em Python pra caminho com espaço/acento não quebrar.
    return (
        "#!/usr/bin/env python3\n"
        "# Achar Legenda — botão direito no Nautilus (Scripts).\n"
        "import os, subprocess, sys\n"
        "command = %r\n"
        "extra = %r\n"
        "paths = [p for p in os.environ.get(\n"
        "    'NAUTILUS_SCRIPT_SELECTED_FILE_PATHS', '').splitlines()\n"
        "    if p.strip()]\n"
        "if not paths:\n"
        "    paths = [os.path.join(os.getcwd(), a) for a in sys.argv[1:]]\n"
        "if paths:\n"
        "    subprocess.Popen(command + extra + [paths[0]],\n"
        "                     stdout=subprocess.DEVNULL,\n"
        "                     stderr=subprocess.DEVNULL,\n"
        "                     start_new_session=True)\n"
        % (list(command), list(extra_args)))


_THUNAR_IDS = ("achar-legenda", "achar-legenda-extrair")


def _thunar_uca_path():
    return os.path.join(_linux_config_home(), "Thunar", "uca.xml")


def _thunar_install(command):
    import xml.etree.ElementTree as ET
    path = _thunar_uca_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        tree = ET.parse(path)
        root = tree.getroot()
    except Exception:
        root = ET.Element("actions")
        tree = ET.ElementTree(root)
    for action in list(root.findall("action")):
        uid = action.findtext("unique-id")
        if uid in _THUNAR_IDS:
            root.remove(action)
    videos = ";".join("*" + ext for ext in core.VIDEO_EXTS) + ";"
    specs = [
        ("achar-legenda", "Achar legenda",
         "Achar legenda em português deste vídeo/pasta",
         _desktop_exec(command, ["%f"]), "achar-legenda",
         videos, ("video-files", "directories")),
        ("achar-legenda-extrair", "Extrair legenda embutida",
         "Tirar uma legenda de dentro do MKV",
         _desktop_exec(command, ["--extrair", "%f"]),
         "achar-legenda", "*.mkv;", ("video-files",)),
    ]
    for uid, name, desc, cmd, icon, patterns, kinds in specs:
        action = ET.SubElement(root, "action")
        for tag, text in (("icon", icon), ("name", name),
                          ("submenu", ""), ("unique-id", uid),
                          ("command", cmd), ("description", desc),
                          ("patterns", patterns)):
            el = ET.SubElement(action, tag)
            el.text = text
        for kind in kinds:
            ET.SubElement(action, kind)
    tree.write(path, encoding="UTF-8", xml_declaration=True)


def _thunar_remove():
    import xml.etree.ElementTree as ET
    path = _thunar_uca_path()
    if not os.path.isfile(path):
        return
    try:
        tree = ET.parse(path)
        root = tree.getroot()
    except Exception:
        return
    changed = False
    for action in list(root.findall("action")):
        if action.findtext("unique-id") in _THUNAR_IDS:
            root.remove(action)
            changed = True
    if changed:
        tree.write(path, encoding="UTF-8", xml_declaration=True)


def linux_integration_paths():
    data = _linux_data_home()
    return {
        "nautilus": [
            os.path.join(data, "nautilus", "scripts",
                         "Achar legenda"),
            os.path.join(data, "nautilus", "scripts",
                         "Extrair legenda embutida"),
        ],
        "dolphin": [
            os.path.join(data, "kio", "servicemenus",
                         "achar-legenda.desktop"),
            os.path.join(data, "kio", "servicemenus",
                         "achar-legenda-extrair.desktop"),
        ],
        "thunar": [_thunar_uca_path()],
        "desktop": [
            os.path.join(data, "applications",
                         "achar-legenda.desktop")],
        "icon": [
            os.path.join(data, "icons", "hicolor", "256x256",
                         "apps", "achar-legenda.png")],
    }


def linux_menu_status():
    paths = linux_integration_paths()
    if all(os.path.isfile(p) for p in paths["nautilus"]) and \
            all(os.path.isfile(p) for p in paths["dolphin"]):
        return "instalado"
    if any(os.path.isfile(p) for group in paths.values()
           for p in group):
        return "parcial"
    return None


def install_linux_menus(command=None):
    """Instala botão direito (Nautilus/Dolphin/Thunar), atalho no
    menu de aplicativos e ícone. Só na pasta do usuário."""
    import shutil
    command = command or linux_self_command()
    paths = linux_integration_paths()
    # Ícone no tema do usuário (os .desktop chamam pelo nome).
    if os.path.isfile(ICON_PNG):
        os.makedirs(os.path.dirname(paths["icon"][0]), exist_ok=True)
        shutil.copyfile(ICON_PNG, paths["icon"][0])
    # Nautilus: dois scripts executáveis.
    for path, extra in ((paths["nautilus"][0], []),
                        (paths["nautilus"][1], ["--extrair"])):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(_nautilus_script(command, extra))
        os.chmod(path, 0o755)
    # Dolphin: service menus. O de extrair tem MimeType só de
    # MKV, então nem aparece nos outros arquivos.
    dolphin_specs = [
        (paths["dolphin"][0], "video/*;inode/directory;", "achar",
         "Achar legenda", _desktop_exec(command, ["%f"])),
        (paths["dolphin"][1], "video/x-matroska;", "extrair",
         "Extrair legenda embutida",
         _desktop_exec(command, ["--extrair", "%f"])),
    ]
    for path, mimes, action_id, label, exec_line in dolphin_specs:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(
                "[Desktop Entry]\n"
                "Type=Service\n"
                "X-KDE-ServiceTypes=KonqPopupMenu/Plugin\n"
                "MimeType=%s\n"
                "Actions=%s;\n"
                "Icon=achar-legenda\n"
                "\n"
                "[Desktop Action %s]\n"
                "Name=%s\n"
                "Icon=achar-legenda\n"
                "Exec=%s\n"
                % (mimes, action_id, action_id, label, exec_line))
    # Thunar: ações personalizadas (preserva as outras).
    _thunar_install(command)
    # Atalho no menu de aplicativos.
    os.makedirs(os.path.dirname(paths["desktop"][0]), exist_ok=True)
    with open(paths["desktop"][0], "w", encoding="utf-8") as f:
        f.write(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Achar Legenda\n"
            "GenericName=Legendas em português\n"
            "Comment=Acha legendas em português e salva ao lado "
            "do vídeo\n"
            "Exec=%s\n"
            "Icon=achar-legenda\n"
            "Terminal=false\n"
            "Categories=AudioVideo;Utility;\n"
            "MimeType=video/x-matroska;video/mp4;video/x-msvideo;"
            "video/quicktime;video/x-ms-wmv;video/mpeg;video/webm;\n"
            "StartupWMClass=Achar Legenda\n"
            % _desktop_exec(command, ["%f"]))
    cfg = load_config()
    cfg["menu_installed"] = True
    cfg["menu_removed"] = False
    cfg["menu_mode"] = "linux"
    cfg["menu_version"] = core.VERSION
    save_config(cfg)
    return "linux"


def remove_linux_menus():
    paths = linux_integration_paths()
    for group in ("nautilus", "dolphin", "desktop", "icon"):
        for path in paths[group]:
            try:
                os.remove(path)
            except OSError:
                pass
    _thunar_remove()
    cfg = load_config()
    cfg["menu_installed"] = False
    cfg["menu_removed"] = True
    cfg["menu_mode"] = None
    cfg["menu_version"] = core.VERSION
    save_config(cfg)


def _notice_window(title, heading, body, auto_close_ms=None,
                   error_text=None):
    """Avisinho com a logo. Com auto_close_ms, fecha sozinho.

    Se error_text vier, mostra o erro copiável e NÃO fecha sozinho.
    """
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title(title)
    root.resizable(False, False)
    set_window_icon(root)
    frame = ttk.Frame(root, padding=(18, 16, 18, 16))
    frame.pack(fill="both", expand=True)
    logo = None
    try:
        if os.path.isfile(ICON_PNG):
            logo = tk.PhotoImage(file=ICON_PNG).subsample(4, 4)
            ttk.Label(frame, image=logo).pack(side="left", anchor="n",
                                               padx=(0, 14))
    except Exception:
        logo = None
    texts = ttk.Frame(frame)
    texts.pack(side="left", fill="both", expand=True)
    ttk.Label(texts, text=heading,
              font=("Segoe UI", 13, "bold"),
              foreground="#0b5563").pack(anchor="w")
    ttk.Label(texts, text=body, font=("Segoe UI", 10),
              wraplength=380, justify="left").pack(anchor="w", pady=(6, 0))
    if error_text:
        box = tk.Text(texts, height=5, width=52, font=("Consolas", 9),
                      wrap="word")
        box.insert("1.0", error_text)
        box.configure(state="disabled")
        box.pack(fill="x", pady=(10, 0))
        btns = ttk.Frame(texts)
        btns.pack(anchor="w", pady=(10, 0))

        def copy_error():
            root.clipboard_clear()
            root.clipboard_append(error_text)
            root.update()

        ttk.Button(btns, text="Copiar erro",
                   command=copy_error).pack(side="left")
        ttk.Button(btns, text="Fechar",
                   command=root.destroy).pack(side="left", padx=8)
    # Centraliza na tela.
    root.update_idletasks()
    width, height = root.winfo_reqwidth(), root.winfo_reqheight()
    x = (root.winfo_screenwidth() - width) // 2
    y = (root.winfo_screenheight() - height) // 2
    root.geometry("+%d+%d" % (x, y))
    root.lift()
    root.focus_force()
    if auto_close_ms:
        root.after(auto_close_ms, root.destroy)
        root.bind("<Button-1>", lambda _e: root.destroy())
        root.bind("<Key>", lambda _e: root.destroy())
    root.mainloop()


def run_install_and_close():
    """Dois cliques no .exe: instala/atualiza, avisa e fecha sozinho.

    O submenu continua funcionando depois, sem janela/processo aberto.
    Abrir o executável de propósito é pedido de instalar, mesmo se o
    submenu tinha sido removido antes.
    """
    try:
        mode = install_menu_with_fallback()
    except Exception as e:
        _notice_window(
            "Achar Legenda",
            "Não consegui instalar",
            "O Achar Legenda não conseguiu instalar o item no menu "
            "do botão direito. O erro está aqui embaixo — você pode "
            "copiar e me mandar.",
            error_text=str(e))
        return 1
    try:
        notice_ms = int(os.environ.get("ACHAR_LEGENDA_NOTICE_MS", "3500"))
    except ValueError:
        notice_ms = 3500
    if mode == "submenu":
        body = ("Pronto! Clique com o botão direito num filme ou "
                "série e passe o mouse em “Achar legenda”.\n"
                "Numa pasta de série, o botão direito baixa as "
                "legendas da temporada de uma vez. Num arquivo "
                "MKV, logo abaixo fica “Extrair legenda "
                "embutida”: passe o mouse e escolha qual legenda "
                "de dentro do vídeo quer tirar.\n"
                "Esta janelinha fecha sozinha — o Achar Legenda "
                "continua funcionando no menu.")
    else:
        body = ("Pronto! Clique com o botão direito num filme ou "
                "série e clique em “Achar legenda”.\n"
                "Numa pasta de série, o botão direito baixa as "
                "legendas da temporada de uma vez. Num arquivo "
                "MKV, “Extrair legenda embutida” tira a legenda "
                "em português de dentro do vídeo.\n"
                "Esta janelinha fecha sozinha — o Achar Legenda "
                "continua funcionando no menu.")
    _notice_window("Achar Legenda", "✔ Achar Legenda instalado!", body,
                   auto_close_ms=max(500, notice_ms))
    return 0


def run_submenu_search(video, lang="pt-BR"):
    """Helper escondido do submenu: busca e grava o cache JSON."""
    payload, from_cache, elapsed = core.submenu_search(
        video, lang=lang, config=load_config(), cache_dir=CACHE_DIR)
    print(json.dumps({
        "status": payload.get("status"),
        "items": len(payload.get("items") or []),
        "from_cache": from_cache,
        "elapsed_s": round(elapsed, 2),
        "cache": core.submenu_cache_path(CACHE_DIR, video, lang),
    }, ensure_ascii=False))
    return 0


def run_embedded_tracks(video):
    """Helper escondido da caixinha de faixas: lê e grava o cache."""
    payload, from_cache, elapsed = core.embedded_tracks_search(
        video, cache_dir=CACHE_DIR)
    print(json.dumps({
        "status": payload.get("status"),
        "items": len(payload.get("items") or []),
        "from_cache": from_cache,
        "elapsed_s": round(elapsed, 2),
        "cache": core.embedded_cache_path(CACHE_DIR, video),
    }, ensure_ascii=False))
    return 0


def run_download_cached(cache_path, index):
    """Baixa a legenda escolhida no submenu (fora do Explorer)."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    cache_abs = os.path.abspath(cache_path)
    if os.path.dirname(cache_abs) != os.path.abspath(CACHE_DIR):
        return 2  # só aceita cache da pasta do próprio app
    payload = core.read_submenu_cache(cache_abs)
    items = (payload or {}).get("items") or []
    if not payload or not (0 <= index < len(items)):
        return 2
    video = payload.get("video") or ""
    result = dict(items[index])
    parsed = core.parse_filename(video)
    if result.get("season") is None:
        result["season"] = parsed.get("season")
        result["episode"] = parsed.get("episode")
    config = load_config()

    root = tk.Tk()
    root.withdraw()
    root.title("Achar Legenda")
    set_window_icon(root)
    dest_srt = os.path.splitext(video)[0] + ".srt"
    if os.path.exists(dest_srt) and not messagebox.askyesno(
            "Já existe uma legenda",
            "Já existe:\n%s\n\nQuer substituir?"
            % os.path.basename(dest_srt)):
        root.destroy()
        return 0

    outcome = {}

    def worker():
        try:
            ext, data, _inner = core.download_result(result, config)
            text = core.decode_subtitle_text(data)
            if "-->" not in text and "[Script Info]" not in text \
                    and "WEBVTT" not in text[:100]:
                raise core.SourceError(
                    "A legenda baixada veio estranha, sem tempos.")
            dest = os.path.splitext(video)[0] + \
                (".srt" if ext == ".srt" else ext)
            if dest != dest_srt and os.path.exists(dest):
                outcome["dest"] = dest
                outcome["ask_replace"] = (dest, text)
                return
            with open(dest, "wb") as f:
                f.write(text.encode("utf-8"))
            outcome["dest"] = dest
        except Exception as e:
            outcome["error"] = str(e)

    def finish():
        if outcome.get("ask_replace"):
            dest, text = outcome.pop("ask_replace")
            if messagebox.askyesno(
                    "Já existe uma legenda",
                    "Já existe:\n%s\n\nQuer substituir?"
                    % os.path.basename(dest)):
                try:
                    with open(dest, "wb") as f:
                        f.write(text.encode("utf-8"))
                    outcome["dest"] = dest
                except Exception as e:
                    outcome["error"] = str(e)
            else:
                root.destroy()
                return
        if outcome.get("error"):
            try:
                import winsound
                winsound.PlaySound("SystemHand",
                                   winsound.SND_ALIAS | winsound.SND_ASYNC)
            except Exception:
                pass
            messagebox.showerror(
                "Não consegui baixar",
                "Não consegui baixar essa legenda: %s.\n\n"
                "Abra o Achar Legenda completo pelo submenu e tente outra "
                "legenda da lista." % outcome["error"])
            root.destroy()
            return
        dest = outcome.get("dest") or dest_srt
        try:
            import winsound
            winsound.PlaySound("SystemNotification",
                               winsound.SND_ALIAS | winsound.SND_ASYNC)
        except Exception:
            pass
        popup = tk.Toplevel(root)
        popup.title("Legenda pronta!")
        popup.resizable(False, False)
        ttk.Label(popup, text="✔ Legenda baixada e salva:",
                  font=("Segoe UI", 11, "bold"),
                  padding=(16, 14, 16, 4)).pack(anchor="w")
        ttk.Label(popup, text=os.path.basename(dest),
                  padding=(16, 0, 16, 4)).pack(anchor="w")
        ttk.Label(popup, text="Na mesma pasta do vídeo, com o mesmo "
                              "nome — o player reconhece sozinho.",
                  padding=(16, 0, 16, 10)).pack(anchor="w")
        btns = ttk.Frame(popup, padding=(16, 0, 16, 14))
        btns.pack(fill="x")

        def open_folder():
            open_folder_path(os.path.dirname(os.path.abspath(dest)))
        ttk.Button(btns, text="Abrir pasta",
                   command=open_folder).pack(side="left")
        ttk.Button(btns, text="Fechar",
                   command=root.destroy).pack(side="left", padx=8)
        popup.protocol("WM_DELETE_WINDOW", root.destroy)
        popup.lift()
        popup.focus_force()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    def poll():
        if thread.is_alive():
            root.after(200, poll)
        else:
            finish()
    root.after(200, poll)
    root.mainloop()
    return 0


def run_extract(video, parent=None, on_log=None, track_number=None,
                close_app=None):
    """Extrai uma legenda embutida do MKV (botão direito no .mkv).

    Com track_number, extrai exatamente a faixa que o Carlos
    escolheu na caixinha (qualquer idioma). Sem, a melhor faixa
    em português (botão da janela completa / item simples).
    Salva o .srt ao lado do vídeo com o mesmo nome e mostra o
    pop-up de conclusão com som + "Abrir pasta". Sem legenda
    (ou só de imagem), avisa simples e oferece buscar na
    internet.
    """
    import tkinter as tk
    from tkinter import messagebox, ttk

    standalone = parent is None
    root = tk.Tk() if standalone else tk.Toplevel(parent)
    if standalone:
        root.withdraw()
    root.title("Achar Legenda")
    set_window_icon(root)

    def log(message):
        if on_log:
            on_log(message)

    def write_result(payload):
        # Gancho de teste automatizado (Wine).
        result_path = os.environ.get("ACHAR_LEGENDA_EXTRACT_RESULT")
        if result_path:
            try:
                with open(result_path, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False)
            except OSError:
                pass

    def close():
        root.destroy()

    def open_full():
        close()
        if standalone:
            run_gui(video)
        elif on_log:
            on_log("Abrindo a busca na internet para %s."
                   % os.path.basename(video or ""))

    def show_message(title, heading, body, offer_search=False):
        try:
            import winsound
            winsound.PlaySound("SystemHand" if offer_search
                               else "SystemNotification",
                               winsound.SND_ALIAS | winsound.SND_ASYNC)
        except Exception:
            pass
        popup = tk.Toplevel(root)
        popup.title(title)
        popup.resizable(False, False)
        ttk.Label(popup, text=heading, font=("Segoe UI", 11, "bold"),
                  wraplength=420,
                  padding=(16, 14, 16, 6)).pack(anchor="w")
        ttk.Label(popup, text=body, wraplength=420,
                  padding=(16, 0, 16, 10)).pack(anchor="w")
        btns = ttk.Frame(popup, padding=(16, 0, 16, 14))
        btns.pack(fill="x")
        if offer_search:
            ttk.Button(btns, text="Buscar na internet",
                       command=open_full).pack(side="left")
        ttk.Button(btns, text="Fechar", command=close).pack(
            side="left", padx=8 if offer_search else 0)
        popup.protocol("WM_DELETE_WINDOW", close)
        popup.lift()
        popup.focus_force()
        if os.environ.get("ACHAR_LEGENDA_EXTRACT_AUTOCLOSE") == "1":
            root.after(600, close)

    def show_done(dest, cues):
        try:
            import winsound
            winsound.PlaySound("SystemNotification",
                               winsound.SND_ALIAS | winsound.SND_ASYNC)
        except Exception:
            pass
        popup = tk.Toplevel(root)
        popup.title("Legenda pronta!")
        popup.resizable(False, False)
        ttk.Label(popup, text="✔ Legenda extraída e salva:",
                  font=("Segoe UI", 11, "bold"),
                  padding=(16, 14, 16, 4)).pack(anchor="w")
        ttk.Label(popup, text=os.path.basename(dest),
                  padding=(16, 0, 16, 4)).pack(anchor="w")
        ttk.Label(popup,
                  text="Tirei %d falas de dentro do MKV, na mesma "
                       "pasta do vídeo e com o mesmo nome — o "
                       "player reconhece sozinho." % cues,
                  wraplength=420,
                  padding=(16, 0, 16, 10)).pack(anchor="w")
        btns = ttk.Frame(popup, padding=(16, 0, 16, 14))
        btns.pack(fill="x")

        def finish_popup():
            # Extraindo a partir da janela completa, Fechar encerra
            # o aplicativo; pelo botão direito, só este pop-up.
            if popup_close_action(close_app is not None) == "app":
                close_app()
            else:
                close()

        def open_folder():
            open_folder_path(os.path.dirname(os.path.abspath(dest)))
            finish_popup()
        ttk.Button(btns, text="Abrir pasta",
                   command=open_folder).pack(side="left")
        ttk.Button(btns, text="Fechar", command=finish_popup).pack(
            side="left", padx=8)
        popup.protocol("WM_DELETE_WINDOW", finish_popup)
        popup.lift()
        popup.focus_force()
        if os.environ.get("ACHAR_LEGENDA_EXTRACT_AUTOCLOSE") == "1":
            root.after(600, finish_popup)

    waiting = tk.Toplevel(root)
    waiting.title("Achar Legenda")
    waiting.resizable(False, False)
    ttk.Label(waiting, text="Extraindo a legenda escolhida "
                            "de dentro do MKV…"
                            if track_number is not None else
                            "Extraindo a legenda em português "
                            "de dentro do MKV…",
              font=("Segoe UI", 11), padding=(16, 14, 16, 14)).pack()
    waiting.lift()

    outcome = {}

    def worker():
        try:
            outcome["result"] = core.extract_embedded_subtitle(
                video, track_number=track_number)
        except Exception as e:
            outcome["error"] = str(e)

    def finish():
        waiting.destroy()
        if outcome.get("error"):
            write_result({"status": "erro",
                          "error": outcome["error"]})
            log("Extrair legenda embutida: %s" % outcome["error"])
            show_message("Não consegui extrair",
                         "Não consegui extrair a legenda deste MKV.",
                         outcome["error"], offer_search=True)
            return
        result = outcome.get("result") or {}
        status = result.get("status")
        if status == "sem-legenda":
            write_result({"status": status})
            show_message(
                "Sem legenda embutida",
                "Este MKV não tem legenda embutida.",
                "Quer que eu busque a legenda em português na "
                "internet?", offer_search=True)
            return
        if status == "sem-pt":
            write_result({"status": status})
            show_message(
                "Sem legenda em português",
                "Este MKV não tem legenda em português embutida.",
                "Ele tem legenda em outro idioma, mas eu não "
                "extraio sem você pedir. Quer buscar a em "
                "português na internet?", offer_search=True)
            return
        if status == "imagem":
            write_result({"status": status})
            show_message(
                "Legenda de imagem",
                "Essa legenda deste MKV é de imagem "
                "(PGS/VobSub)." if track_number is not None else
                "A legenda em português deste MKV é de imagem "
                "(PGS/VobSub).",
                "Legenda de imagem não dá para transformar em "
                "arquivo de texto (.srt) sem ler as imagens uma "
                "a uma. Quer buscar a legenda em português na "
                "internet?", offer_search=True)
            return
        dest = os.path.splitext(video)[0] + ".srt"
        if os.path.exists(dest) and not messagebox.askyesno(
                "Já existe uma legenda",
                "Já existe:\n%s\n\nQuer substituir pela legenda "
                "extraída do MKV?" % os.path.basename(dest),
                parent=root):
            write_result({"status": "cancelado"})
            close()
            return
        try:
            with open(dest, "wb") as f:
                f.write(result["text"].encode("utf-8"))
        except OSError as e:
            write_result({"status": "erro", "error": str(e)})
            show_message("Não consegui salvar",
                         "Não consegui salvar a legenda extraída.",
                         str(e), offer_search=False)
            return
        write_result({"status": "ok", "dest": dest,
                      "cues": result.get("cues"),
                      "bytes": len(result["text"].encode("utf-8")),
                      "track": {k: result["track"].get(k) for k in
                                ("number", "codec", "language",
                                 "language_bcp47", "name")}})
        log("Legenda extraída do MKV: %s (%d falas)."
            % (os.path.basename(dest), result.get("cues") or 0))
        show_done(dest, result.get("cues") or 0)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    def poll():
        if thread.is_alive():
            root.after(200, poll)
        else:
            finish()
    root.after(200, poll)
    if standalone:
        root.mainloop()
    return root


def run_extract_chooser(video):
    """Linux: janelinha com as legendas de dentro do MKV.

    No Windows essa escolha mora na caixinha do Explorer; no
    Linux o clique em "Extrair legenda embutida" abre esta
    janelinha: português primeiro, imagem marcada e desabilitada,
    clicar numa faixa extrai aquela. Sem legenda embutida (ou
    arquivo que não é MKV), avisa com educação e oferece buscar
    na internet.
    """
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Extrair legenda embutida")
    root.resizable(False, False)
    set_window_icon(root)
    frame = ttk.Frame(root, padding=(18, 16, 18, 16))
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Legendas de dentro do vídeo",
              font=("Segoe UI", 13, "bold"),
              foreground="#0b5563").pack(anchor="w")
    ttk.Label(frame, text=os.path.basename(video or ""),
              font=("Segoe UI", 10), foreground="#44565c",
              wraplength=460).pack(anchor="w", pady=(2, 10))

    def close_and_search():
        root.destroy()
        run_gui(video)

    def message(heading, body):
        ttk.Label(frame, text=heading,
                  font=("Segoe UI", 11, "bold"),
                  wraplength=460).pack(anchor="w")
        ttk.Label(frame, text=body, font=("Segoe UI", 10),
                  wraplength=460).pack(anchor="w", pady=(4, 12))
        btns = ttk.Frame(frame)
        btns.pack(anchor="w")
        ttk.Button(btns, text="Buscar na internet",
                   command=close_and_search).pack(side="left")
        ttk.Button(btns, text="Fechar",
                   command=root.destroy).pack(side="left", padx=8)

    if not (video or "").lower().endswith(".mkv"):
        message("Isso só funciona em MKV",
                "Extrair legenda embutida é só para arquivo .mkv. "
                "Para este vídeo, posso buscar a legenda em "
                "português na internet.")
        root.mainloop()
        return 0
    try:
        items = core.embedded_track_items(video)
    except Exception as e:
        message("Não consegui ler este MKV", str(e))
        root.mainloop()
        return 0
    if not items:
        message("Sem legenda embutida",
                "Este MKV não tem legenda embutida. Quer que eu "
                "busque a legenda em português na internet?")
        root.mainloop()
        return 0
    ttk.Label(frame, text="Clique na legenda que você quer "
                          "extrair:",
              font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 6))

    def choose(item):
        track = item.get("track")
        root.destroy()
        run_extract(video, track_number=track)

    for item in items:
        label = item.get("label") or "Legenda"
        if item.get("image"):
            label += " (imagem, não dá para extrair como texto)"
        btn = ttk.Button(
            frame, text=label,
            state="normal" if item.get("extractable")
            else "disabled",
            command=lambda it=item: choose(it))
        btn.pack(fill="x", pady=2)
    btns = ttk.Frame(frame, padding=(0, 12, 0, 0))
    btns.pack(fill="x")
    ttk.Button(btns, text="Buscar na internet",
               command=close_and_search).pack(side="left")
    ttk.Button(btns, text="Fechar",
               command=root.destroy).pack(side="left", padx=8)
    root.update_idletasks()
    width, height = root.winfo_reqwidth(), root.winfo_reqheight()
    x = (root.winfo_screenwidth() - width) // 2
    y = (root.winfo_screenheight() - height) // 2
    root.geometry("+%d+%d" % (x, y))
    root.lift()
    root.focus_force()
    # Gancho de teste automatizado: clica sozinho na primeira
    # faixa extraível (ou na de número pedido).
    auto = os.environ.get("ACHAR_LEGENDA_EXTRACT_AUTO_TRACK")
    if auto:
        for item in items:
            if item.get("extractable") and (
                    auto == "primeira"
                    or str(item.get("track")) == auto):
                root.after(400, lambda it=item: choose(it))
                break
    root.mainloop()
    return 0


def main():
    args = [a for a in sys.argv[1:]]
    if IS_LINUX:
        if "--install-linux" in args:
            install_linux_menus()
            print("Botão direito instalado (Nautilus, Dolphin e "
                  "Thunar) + atalho no menu de aplicativos.")
            return 0
        if "--remove-linux" in args:
            remove_linux_menus()
            print("Botão direito e atalho removidos. Suas "
                  "configurações e chaves ficaram guardadas.")
            return 0
        if "--linux-status" in args:
            print(linux_menu_status() or "nenhum")
            return 0
    if "--install-menu" in args:
        print(install_menu_with_fallback())
        return 0
    if "--remove-menu" in args:
        remove_menu_everything()
        return 0
    if "--menu-status" in args:
        print(core.context_menu_status(MENU_DLL) or "nenhum")
        return 0
    if "--submenu-search" in args:
        idx = args.index("--submenu-search")
        video = args[idx + 1] if idx + 1 < len(args) else ""
        lang = "pt-BR"
        if "--lang" in args:
            li = args.index("--lang")
            if li + 1 < len(args):
                lang = args[li + 1]
        return run_submenu_search(video, lang)
    if "--faixas-embutidas" in args:
        idx = args.index("--faixas-embutidas")
        video = args[idx + 1] if idx + 1 < len(args) else ""
        return run_embedded_tracks(video)
    if "--download-cached" in args:
        idx = args.index("--download-cached")
        cache_path = args[idx + 1] if idx + 1 < len(args) else ""
        try:
            index = int(args[idx + 2])
        except (IndexError, ValueError):
            return 2
        return run_download_cached(cache_path, index)
    mode, video = core.launch_mode(args)
    if mode == "install-close":
        if IS_LINUX:
            # No Linux, abrir o app abre a janela (o botão
            # direito é instalado pelo instalador, ou sozinho na
            # primeira abertura da janela).
            run_gui(None)
            return 0
        return run_install_and_close()
    if mode == "pasta":
        run_folder_window(video)
        return 0
    if mode == "extrair":
        if IS_LINUX:
            return run_extract_chooser(video)
        run_extract(video)
        return 0
    if mode == "extrair-faixa":
        path, track = video
        run_extract(path, track_number=track)
        return 0
    demo = "--demo" in args
    run_gui(video, demo=demo)
    return 0


def run_folder_window(folder, parent=None, close_app=None):
    """Janelinha da pasta/temporada: marca os vídeos e baixa de uma vez.

    Quem já tem legenda vem desmarcado; quem não tem vem marcado.
    Baixa a melhor legenda de cada marcado, um por um, com
    progresso, e no fim mostra o resuminho.
    """
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    config = load_config()
    scan = core.scan_folder(folder or "")
    items = scan["items"]

    if parent is not None:
        root = tk.Toplevel(parent)
    else:
        root = tk.Tk()
    root.title("Achar Legenda — pasta")
    root.geometry("860x620")
    root.minsize(680, 440)
    set_window_icon(root)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("Header.TLabel", font=("Segoe UI", 15, "bold"),
                    foreground="#0b5563")
    style.configure("Sub.TLabel", font=("Segoe UI", 10),
                    foreground="#44565c")
    style.configure("Accent.TButton", font=("Segoe UI", 11, "bold"),
                    padding=(14, 7))
    style.configure("Treeview", font=("Segoe UI", 10), rowheight=26)
    style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))

    header = ttk.Frame(root, padding=(16, 12, 16, 4))
    header.pack(fill="x")
    try:
        if os.path.isfile(ICON_PNG):
            root._logo = tk.PhotoImage(file=ICON_PNG).subsample(5, 5)
            ttk.Label(header, image=root._logo).pack(
                side="left", padx=(0, 10))
    except Exception:
        pass
    titles = ttk.Frame(header)
    titles.pack(side="left", fill="x", expand=True)
    ttk.Label(titles, text="Legendas da pasta",
              style="Header.TLabel").pack(anchor="w")
    ttk.Label(titles, text=scan["folder"] or folder or "",
              style="Sub.TLabel").pack(anchor="w")

    sem_legenda = sum(1 for i in items if not i["has_subtitle"])
    com_legenda = len(items) - sem_legenda
    if not items:
        intro_text = ("Não achei nenhum vídeo nesta pasta nem nas "
                      "subpastas dela.")
    else:
        intro_text = (
            "Achei %d vídeo(s): %d sem legenda (marcados) e %d que "
            "já têm legenda (desmarcados). Clique na caixinha para "
            "marcar ou desmarcar, depois aperte “Baixar legendas”."
            % (len(items), sem_legenda, com_legenda))
        if scan["truncated"]:
            intro_text += (
                " Mostrando os primeiros %d de %d vídeos — se "
                "precisar dos outros, abra a subpasta deles."
                % (scan["limit"], scan["total"]))
    ttk.Label(root, text=intro_text, style="Sub.TLabel",
              wraplength=820, padding=(16, 4, 16, 8)).pack(
                  anchor="w", fill="x")

    tree = ttk.Treeview(root, columns=("check", "video", "status"),
                        show="headings", selectmode="browse")
    tree.heading("check", text="Baixar?")
    tree.heading("video", text="Vídeo (pasta e subpastas)")
    tree.heading("status", text="Situação")
    tree.column("check", width=80, anchor="center", stretch=False)
    tree.column("video", width=520, anchor="w")
    tree.column("status", width=220, anchor="w")
    tree.pack(fill="both", expand=True, padx=12, pady=(0, 6))

    state = {"busy": False, "selected": {}}
    for idx, item in enumerate(items):
        state["selected"][idx] = bool(item["selected"])
        tree.insert("", "end", iid=str(idx), values=(
            "☑" if item["selected"] else "☐",
            item["rel"],
            "✔ já tem legenda" if item["has_subtitle"]
            else "sem legenda"))

    def refresh_row(idx):
        values = list(tree.item(str(idx), "values"))
        values[0] = "☑" if state["selected"][idx] else "☐"
        tree.item(str(idx), values=values)

    def toggle(idx):
        if state["busy"] or idx not in state["selected"]:
            return
        state["selected"][idx] = not state["selected"][idx]
        refresh_row(idx)

    def on_click(event):
        if tree.identify_column(event.x) != "#1":
            return
        row = tree.identify_row(event.y)
        if row:
            toggle(int(row))

    def on_double(event):
        row = tree.identify_row(event.y)
        if row:
            toggle(int(row))

    tree.bind("<Button-1>", on_click)
    tree.bind("<Double-1>", on_double)

    progress = ttk.Progressbar(root, mode="determinate", maximum=100)
    progress.pack(fill="x", padx=12, pady=(2, 4))
    status_var = tk.StringVar(
        value="Pronto para baixar." if items else
        "Escolha outra pasta para procurar vídeos.")
    ttk.Label(root, textvariable=status_var, style="Sub.TLabel",
              padding=(16, 0, 16, 4)).pack(anchor="w", fill="x")
    summary_var = tk.StringVar(value="")
    ttk.Label(root, textvariable=summary_var,
              font=("Segoe UI", 11, "bold"), foreground="#0b5563",
              wraplength=820, padding=(16, 0, 16, 6)).pack(
                  anchor="w", fill="x")

    actions = ttk.Frame(root, padding=(12, 2, 12, 12))
    actions.pack(fill="x")
    download_btn = ttk.Button(actions, text="↓ Baixar legendas",
                              style="Accent.TButton")
    download_btn.pack(side="left")

    def mark_only_missing():
        for idx, item in enumerate(items):
            state["selected"][idx] = not item["has_subtitle"]
            refresh_row(idx)

    def unmark_all():
        for idx in range(len(items)):
            state["selected"][idx] = False
            refresh_row(idx)

    def choose_other():
        path = filedialog.askdirectory(
            title="Escolher pasta da série/filmes")
        if path:
            root.destroy()
            run_folder_window(path, parent=parent, close_app=close_app)

    ttk.Button(actions, text="Marcar só sem legenda",
               command=mark_only_missing).pack(side="left", padx=(10, 0))
    ttk.Button(actions, text="Desmarcar todos",
               command=unmark_all).pack(side="left", padx=(8, 0))
    ttk.Button(actions, text="Outra pasta…",
               command=choose_other).pack(side="left", padx=(8, 0))
    ttk.Button(actions, text="Fechar",
               command=root.destroy).pack(side="right")

    def set_row_status(idx, text):
        values = list(tree.item(str(idx), "values"))
        values[2] = text
        tree.item(str(idx), values=values)
        tree.see(str(idx))

    def do_batch():
        if state["busy"]:
            return
        chosen = [idx for idx in range(len(items))
                  if state["selected"][idx]]
        if not chosen:
            messagebox.showinfo(
                "Nenhum vídeo marcado",
                "Marque pelo menos um vídeo na caixinha para eu "
                "baixar a legenda dele.")
            return
        state["busy"] = True
        download_btn.configure(state="disabled")
        summary_var.set("")
        progress.configure(value=0, maximum=len(chosen))
        by_path = {items[idx]["path"]: idx for idx in chosen}

        def on_progress(current, total, video, result):
            idx = by_path.get(video)

            def update():
                if result is None:
                    status_var.set("Baixando %d de %d: %s"
                                   % (current, total,
                                      os.path.basename(video)))
                    if idx is not None:
                        set_row_status(idx, "procurando legenda…")
                else:
                    progress.configure(value=current)
                    if idx is not None:
                        if result.get("ok"):
                            set_row_status(idx, "✔ legenda baixada")
                        else:
                            set_row_status(idx, "✖ ficou sem")
            root.after(0, update)

        def worker():
            summary = core.run_batch(
                [items[idx]["path"] for idx in chosen],
                config=config, lang="pt-BR", progress=on_progress)

            def finish():
                state["busy"] = False
                download_btn.configure(state="normal")
                status_var.set("Terminou.")
                detail = summary["text"]
                if summary["sem"]:
                    detail += "\nFicaram sem: " + "; ".join(
                        "%s (%s)" % (os.path.basename(r["video"]),
                                     r.get("motivo") or "sem legenda")
                        for r in summary["sem"])
                summary_var.set(detail)
                # Gancho de teste automatizado (Wine).
                result_path = os.environ.get(
                    "ACHAR_LEGENDA_BATCH_RESULT")
                if result_path:
                    try:
                        with open(result_path, "w",
                                  encoding="utf-8") as f:
                            json.dump({
                                "folder": scan["folder"],
                                "items": [{
                                    "rel": i["rel"],
                                    "has_subtitle": i["has_subtitle"],
                                    "selected": i["selected"],
                                } for i in items],
                                "text": summary["text"],
                                "baixadas": [
                                    {"video": r["video"],
                                     "dest": r.get("dest"),
                                     "bytes": r.get("bytes"),
                                     "timestamps": r.get("timestamps")}
                                    for r in summary["baixadas"]],
                                "sem": [
                                    {"video": r["video"],
                                     "motivo": r.get("motivo")}
                                    for r in summary["sem"]],
                            }, f, ensure_ascii=False, indent=2)
                    except OSError:
                        pass
                try:
                    import winsound
                    winsound.PlaySound(
                        "SystemNotification",
                        winsound.SND_ALIAS | winsound.SND_ASYNC)
                except Exception:
                    pass
                if os.environ.get(
                        "ACHAR_LEGENDA_BATCH_AUTOCLOSE") == "1":
                    root.after(400, root.destroy)
                    return
                popup = tk.Toplevel(root)
                popup.title("Legendas da pasta")
                popup.resizable(False, False)
                ttk.Label(popup, text="✔ " + summary["text"],
                          font=("Segoe UI", 11, "bold"),
                          wraplength=420,
                          padding=(16, 14, 16, 6)).pack(anchor="w")
                if summary["sem"]:
                    ttk.Label(
                        popup,
                        text="Ficaram sem:\n" + "\n".join(
                            "• %s — %s"
                            % (os.path.basename(r["video"]),
                               r.get("motivo") or "sem legenda")
                            for r in summary["sem"]),
                        wraplength=420,
                        padding=(16, 0, 16, 8)).pack(anchor="w")
                btns = ttk.Frame(popup, padding=(16, 0, 16, 14))
                btns.pack(fill="x")

                def finish_popup():
                    # Pasta aberta da janela completa: Fechar encerra
                    # o aplicativo. Pasta aberta sozinha pelo botão
                    # direito: fecha só o pop-up e a janelinha fica.
                    if popup_close_action(close_app is not None) == "app":
                        close_app()
                    else:
                        popup.destroy()

                def open_folder():
                    open_folder_path(scan["folder"])
                    finish_popup()
                ttk.Button(btns, text="Abrir pasta",
                           command=open_folder).pack(side="left")
                ttk.Button(btns, text="Fechar",
                           command=finish_popup).pack(
                               side="left", padx=8)
                popup.protocol("WM_DELETE_WINDOW", finish_popup)
                popup.transient(root)
                popup.lift()
                popup.focus_force()

            root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    download_btn.configure(command=do_batch)
    if os.environ.get("ACHAR_LEGENDA_AUTO_BATCH") == "1" and items:
        root.after(700, do_batch)
    if parent is None:
        root.mainloop()
    return root


def run_gui(video=None, demo=False):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    config = load_config()
    root = tk.Tk()
    root.title("Achar Legenda")
    root.geometry("980x760")
    root.minsize(820, 560)
    set_window_icon(root)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("Header.TLabel", font=("Segoe UI", 17, "bold"),
                    foreground="#0b5563")
    style.configure("Sub.TLabel", font=("Segoe UI", 10),
                    foreground="#44565c")
    style.configure("Accent.TButton", font=("Segoe UI", 11, "bold"),
                    padding=(14, 7))
    style.configure("Treeview", font=("Segoe UI", 10), rowheight=26)
    style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))

    state = {"results": [], "video": video, "busy": False,
             "downloading": False}

    header = ttk.Frame(root, padding=(16, 12, 16, 4))
    header.pack(fill="x")
    try:
        if os.path.isfile(ICON_PNG):
            root._logo = tk.PhotoImage(file=ICON_PNG).subsample(5, 5)
            ttk.Label(header, image=root._logo).pack(
                side="left", padx=(0, 10))
    except Exception:
        pass
    ttk.Label(header, text="Achar Legenda",
              style="Header.TLabel").pack(side="left")
    ttk.Label(header, text="v" + core.VERSION,
              style="Sub.TLabel").pack(side="left", padx=(8, 0), pady=(8, 0))

    notebook = ttk.Notebook(root)
    notebook.pack(fill="both", expand=True, padx=12, pady=6)
    tab_search = ttk.Frame(notebook, padding=12)
    tab_sources = ttk.Frame(notebook, padding=12)
    tab_config = ttk.Frame(notebook, padding=12)
    tab_help = ttk.Frame(notebook, padding=12)
    notebook.add(tab_search, text="  Achar legenda  ")
    notebook.add(tab_sources, text="  Fontes  ")
    notebook.add(tab_config, text="  Configurações  ")
    notebook.add(tab_help, text="  Ajuda  ")

    # ---------------------------------------------------------- buscar ---
    video_var = tk.StringVar(value=video or "")
    title_var = tk.StringVar()
    year_var = tk.StringVar()
    season_var = tk.StringVar()
    episode_var = tk.StringVar()
    lang_var = tk.StringVar(value="Português (Brasil)")
    status_var = tk.StringVar(value="Escolha um vídeo ou clique com o "
                                    "botão direito nele > Achar legenda.")

    row = ttk.Frame(tab_search)
    row.pack(fill="x")
    ttk.Label(row, text="Vídeo:").pack(side="left")
    ttk.Entry(row, textvariable=video_var).pack(
        side="left", fill="x", expand=True, padx=8)

    def choose_video():
        path = filedialog.askopenfilename(
            title="Escolher vídeo",
            filetypes=[("Vídeos", "*.mkv *.mp4 *.avi *.mov *.wmv *.m4v "
                                  "*.mpg *.mpeg *.ts *.webm"),
                       ("Todos", "*.*")])
        if path:
            set_video(path, auto_search=True)

    ttk.Button(row, text="Escolher vídeo",
               command=choose_video).pack(side="left")

    def choose_folder():
        path = filedialog.askdirectory(
            title="Escolher pasta da série/filmes")
        if path:
            run_folder_window(path, parent=root, close_app=root.destroy)

    ttk.Button(row, text="Escolher pasta",
               command=choose_folder).pack(side="left", padx=(8, 0))

    fields = ttk.Frame(tab_search)
    fields.pack(fill="x", pady=(10, 4))
    ttk.Label(fields, text="Título:").grid(row=0, column=0, sticky="w")
    ttk.Entry(fields, textvariable=title_var, width=42).grid(
        row=0, column=1, padx=(6, 14), sticky="ew")
    ttk.Label(fields, text="Ano:").grid(row=0, column=2)
    ttk.Entry(fields, textvariable=year_var, width=7).grid(
        row=0, column=3, padx=(6, 14))
    ttk.Label(fields, text="Temporada:").grid(row=0, column=4)
    ttk.Entry(fields, textvariable=season_var, width=5).grid(
        row=0, column=5, padx=(6, 14))
    ttk.Label(fields, text="Episódio:").grid(row=0, column=6)
    ttk.Entry(fields, textvariable=episode_var, width=5).grid(
        row=0, column=7, padx=(6, 14))
    ttk.Label(fields, text="Idioma:").grid(row=0, column=8)
    lang_combo = ttk.Combobox(
        fields, textvariable=lang_var, state="readonly", width=20,
        values=[v["label"] for v in core.LANGUAGES.values()])
    lang_combo.grid(row=0, column=9, padx=(6, 0))
    fields.columnconfigure(1, weight=1)

    menu_row = ttk.Frame(tab_search)
    menu_row.pack(fill="x", pady=(6, 2))
    menu_status = tk.StringVar()

    def refresh_menu_status():
        if IS_LINUX:
            status = linux_menu_status()
            if status == "instalado":
                menu_status.set("Botão direito instalado ✔ "
                                "Nautilus (Scripts), Dolphin e "
                                "Thunar")
            elif status == "parcial":
                menu_status.set("Botão direito instalado em parte "
                                "— clique em “Instalar botão "
                                "direito” para completar")
            else:
                menu_status.set("Botão direito: não instalado")
            return
        status = core.context_menu_status(MENU_DLL)
        if status == "submenu":
            menu_status.set("Botão direito instalado ✔ vídeos e "
                            "pastas  (no Windows 11, pode estar em "
                            "“Mostrar mais opções”)")
        elif status == "atualizar":
            menu_status.set("Botão direito de versão anterior — "
                            "clique em “Instalar submenu” para "
                            "completar com o item da pasta")
        elif status == "antigo":
            menu_status.set("Menu com o nome antigo — clique em "
                            "“Instalar submenu” para atualizar")
        elif status == "simples":
            menu_status.set("Botão direito: item simples instalado "
                            "(reserva — o submenu não registrou)")
        else:
            menu_status.set("Submenu do botão direito: não instalado")

    def install_menu(show_msg=True):
        if IS_LINUX:
            try:
                install_linux_menus()
                config.update(load_config())
                refresh_menu_status()
                log("Botão direito instalado: Nautilus (Scripts), "
                    "Dolphin e Thunar.")
                if show_msg:
                    messagebox.showinfo(
                        "Pronto!",
                        "Agora clique com o botão direito num "
                        "filme ou série e escolha “Achar "
                        "legenda” (no Nautilus, fica em "
                        "“Scripts”).\n\n"
                        "Abre esta janela já buscando, com "
                        "português primeiro e inglês no fim. "
                        "Numa pasta de série, baixa a temporada "
                        "de uma vez. Num MKV, “Extrair legenda "
                        "embutida” abre a listinha das legendas "
                        "de dentro do vídeo.")
            except Exception as e:
                log("Não consegui instalar o botão direito: %s" % e)
                if show_msg:
                    messagebox.showerror(
                        "Ops", "Não consegui instalar o botão "
                        "direito.\n%s" % e)
            return
        try:
            mode = install_menu_with_fallback()
            config.update(load_config())
            refresh_menu_status()
            if mode == "submenu":
                log("Submenu “Achar legenda” instalado no botão "
                    "direito dos vídeos.")
                if show_msg:
                    messagebox.showinfo(
                        "Pronto!",
                        "Agora clique com o botão direito num arquivo "
                        "de vídeo, passe o mouse em “Achar legenda” "
                        "e clique na legenda que quiser.\n\n"
                        "Na primeira vez a caixinha pode demorar "
                        "alguns segundos buscando; depois fica "
                        "guardado e abre rapidinho.\n\n"
                        "No Windows 11, se não aparecer de primeira, "
                        "clique em “Mostrar mais opções”.")
            else:
                log("O submenu não registrou neste Windows; deixei o "
                    "botão simples “Achar legenda” abrindo esta "
                    "janela, para você não ficar sem botão.")
                if show_msg:
                    messagebox.showwarning(
                        "Botão simples instalado",
                        "O submenu não registrou neste Windows, então "
                        "deixei o botão simples “Achar legenda”, "
                        "que abre esta janela já buscando.")
        except Exception as e:
            log("Não consegui instalar o submenu: %s" % e)
            if show_msg:
                messagebox.showerror("Ops", "Não consegui instalar o "
                                     "submenu no menu.\n%s" % e)

    def remove_menu():
        try:
            if IS_LINUX:
                remove_linux_menus()
            else:
                remove_menu_everything()
            config.update(load_config())
            refresh_menu_status()
            log("Botão direito removido do menu.")
        except Exception as e:
            log("Não consegui remover: %s" % e)

    ttk.Button(menu_row,
               text="Instalar botão direito" if IS_LINUX else
               "Instalar submenu no botão direito",
               command=install_menu).pack(side="left")
    ttk.Button(menu_row,
               text="Remover botão direito" if IS_LINUX else
               "Remover submenu",
               command=remove_menu).pack(side="left", padx=8)
    ttk.Label(menu_row, textvariable=menu_status,
              style="Sub.TLabel").pack(side="left", padx=6)
    refresh_menu_status()

    columns = ("fonte", "idioma", "release", "avaliacao",
               "downloads", "match")
    tree = ttk.Treeview(tab_search, columns=columns, show="headings",
                        selectmode="browse")
    for col, text, width in [("fonte", "Fonte", 150),
                             ("idioma", "Idioma", 130),
                             ("release", "Legenda / versão (release)", 430),
                             ("avaliacao", "Avaliação", 90),
                             ("downloads", "Downloads", 100),
                             ("match", "Combina", 80)]:
        tree.heading(col, text=text)
        tree.column(col, width=width, anchor="w" if col == "release"
                    else "center")
    tree.pack(fill="both", expand=True, pady=(8, 6))
    # Separador visual entre PT-BR (primeiro) e inglês (no fim).
    tree.tag_configure("separador-ingles",
                       background="#dceef2",
                       font=("Segoe UI", 10, "bold"),
                       foreground="#0b5563")
    tree.tag_configure("ingles", foreground="#5a6a70")

    actions = ttk.Frame(tab_search)
    actions.pack(fill="x")
    search_btn = ttk.Button(actions, text="Achar legenda",
                            style="Accent.TButton")
    search_btn.pack(side="left")
    download_btn = ttk.Button(actions, text="↓ Baixar legenda escolhida",
                              style="Accent.TButton")
    download_btn.pack(side="left", padx=10)
    extract_btn = ttk.Button(actions,
                             text="Extrair legenda embutida (MKV)",
                             state="disabled")
    extract_btn.pack(side="left")

    def refresh_extract_btn(*_args):
        is_mkv = (video_var.get() or "").lower().endswith(".mkv")
        extract_btn.configure(
            state="normal" if is_mkv and not state["busy"]
            else "disabled")

    def do_extract():
        path = video_var.get().strip()
        if not path.lower().endswith(".mkv"):
            messagebox.showinfo(
                "Só MKV",
                "Extrair legenda embutida é só para arquivo MKV.")
            return
        run_extract(path, parent=root, on_log=log,
                    close_app=root.destroy)

    extract_btn.configure(command=do_extract)
    video_var.trace_add("write", refresh_extract_btn)
    ttk.Label(actions, textvariable=status_var,
              style="Sub.TLabel").pack(side="left", padx=6)

    log_box = tk.Text(tab_search, height=6, font=("Consolas", 9),
                      state="disabled", wrap="word")
    log_box.pack(fill="x", pady=(8, 0))

    last_log = {"message": None}

    def log(message):
        # Não repete a mesma linha duas vezes seguidas no registro
        # (print do Carlos: o mesmo erro de download duplicado).
        if message == last_log["message"]:
            return
        last_log["message"] = message

        def _write():
            log_box.configure(state="normal")
            log_box.insert("end", message + "\n")
            log_box.see("end")
            log_box.configure(state="disabled")
        root.after(0, _write)

    def current_lang():
        for code, info in core.LANGUAGES.items():
            if info["label"] == lang_var.get():
                return code
        return "pt-BR"

    def current_parsed():
        base = core.parse_filename(video_var.get() or title_var.get())
        base["title"] = title_var.get().strip() or base["title"]

        def _int(var):
            try:
                return int(var.get().strip())
            except ValueError:
                return None
        base["year"] = _int(year_var)
        base["season"] = _int(season_var)
        base["episode"] = _int(episode_var)
        return base

    def set_video(path, auto_search=False):
        state["video"] = path
        video_var.set(path)
        parsed = core.parse_filename(path)
        title_var.set(parsed["title"])
        year_var.set(str(parsed["year"] or ""))
        season_var.set(str(parsed["season"] or ""))
        episode_var.set(str(parsed["episode"] or ""))
        log("Vídeo: %s" % os.path.basename(path))
        if parsed["season"] is not None:
            log("Entendi: %s — temporada %d, episódio %d."
                % (parsed["title"], parsed["season"], parsed["episode"]))
        elif parsed["year"]:
            log("Entendi: %s (%d)." % (parsed["title"], parsed["year"]))
        if auto_search:
            root.after(300, do_search)

    def do_search():
        if state["busy"] or state["downloading"]:
            return
        parsed = current_parsed()
        if not parsed["title"]:
            messagebox.showinfo("Falta o título",
                                "Escolha um vídeo ou digite o título "
                                "do filme/série.")
            return
        state["busy"] = True
        search_btn.configure(state="disabled")
        refresh_extract_btn()
        status_var.set("Procurando legendas…")
        for item in tree.get_children():
            tree.delete(item)
        lang = current_lang()

        def worker():
            try:
                results, errors = core.search_full_window(
                    parsed, lang, config,
                    video_path=video_var.get() or None, log=log,
                    parallel=True, overall_timeout=25)
            except Exception as e:
                results, errors = [], {"geral": str(e)}
                log("Não consegui terminar a busca (%s). Tente de novo." % e)

            def done():
                state["busy"] = False
                state["results"] = results
                search_btn.configure(state="normal")
                refresh_extract_btn()
                labels = {c: i["label"] for c, i in core.LANGUAGES.items()}
                pt_count = sum(1 for r in results
                               if r.get("lang") == "pt-BR")
                en_count = sum(1 for r in results
                               if r.get("lang") == "en")
                separator_done = False
                for idx, r in enumerate(results):
                    if (lang == "pt-BR" and en_count
                            and r.get("lang") == "en"
                            and not separator_done):
                        tree.insert(
                            "", "end", iid="separador-ingles",
                            values=("— Em inglês —", "English",
                                    "legendas em inglês, depois das "
                                    "em português", "", "", ""),
                            tags=("separador-ingles",))
                        separator_done = True
                    if r.get("hash_match") or r.get("exact_match"):
                        stars = "✔★★★"
                        release_label = ("✔ igual ao seu arquivo — "
                                         + r["release"])
                    elif int(r.get("match_level") or 0) >= 2:
                        stars = "★★★"
                        release_label = r["release"]
                    elif int(r.get("match_level") or 0) == 1:
                        stars = "★★"
                        release_label = r["release"]
                    else:
                        stars = "★"
                        release_label = r["release"]
                    tree.insert("", "end", iid=str(idx), values=(
                        r["source"], labels.get(r["lang"], r["lang"]),
                        release_label,
                        core.rating_label(r) or "—",
                        r.get("downloads") if r.get("downloads") is not None
                        else "—", stars),
                        tags=("ingles",) if r.get("lang") == "en"
                        else ())
                if results:
                    tree.selection_set("0")
                    if lang == "pt-BR" and en_count:
                        status_var.set(
                            "%d em português e %d em inglês (no fim "
                            "da lista). As em português vêm primeiro."
                            % (pt_count, en_count))
                    elif lang == "pt-BR" and not pt_count:
                        status_var.set(
                            "Nenhuma em português; %d em inglês no "
                            "fim da lista." % en_count)
                    if lang == "pt-BR" and en_count:
                        pass  # status já mostra PT + inglês
                    elif results[0].get("hash_match"):
                        status_var.set(
                            "%d legenda(s). A primeira foi reconhecida "
                            "pela impressão digital do seu arquivo ✔"
                            % len(results))
                    elif results[0].get("exact_match"):
                        status_var.set(
                            "%d legenda(s). A primeira é igualzinha ao "
                            "nome do seu arquivo ✔" % len(results))
                    else:
                        status_var.set(
                            "%d legenda(s) encontrada(s). A primeira "
                            "é a que mais combina com seu arquivo."
                            % len(results))
                    # Gancho de teste automatizado (Wine): grava as
                    # linhas da lista (PT, separador, inglês).
                    gui_result = os.environ.get(
                        "ACHAR_LEGENDA_GUI_RESULT")
                    if gui_result:
                        try:
                            rows = []
                            for iid in tree.get_children():
                                rows.append({
                                    "iid": iid,
                                    "values": list(
                                        tree.item(iid, "values")),
                                    "tags": list(tree.item(iid, "tags")),
                                })
                            with open(gui_result, "w",
                                      encoding="utf-8") as f:
                                json.dump(
                                    {"status": status_var.get(),
                                     "rows": rows,
                                     "langs": [r.get("lang")
                                               for r in results]},
                                    f, ensure_ascii=False)
                        except Exception:
                            pass
                    # Gancho de teste automatizado (Wine): baixa a 1ª.
                    if os.environ.get("ACHAR_LEGENDA_AUTO_DOWNLOAD") == "1" \
                            or os.environ.get(
                                "BUSCADOR_AUTO_DOWNLOAD") == "1":
                        root.after(800, do_download)
                else:
                    status_var.set("Nenhuma legenda automática encontrada. "
                                   "Veja a aba Fontes para abrir nos sites.")
                    log("Nenhuma legenda automática. Confira o título/"
                        "ano/episódio ou abra uma fonte na aba Fontes.")
            root.after(0, done)
        threading.Thread(target=worker, daemon=True).start()

    def do_download():
        if state["busy"] or state["downloading"]:
            return
        selection = tree.selection()
        if not selection:
            messagebox.showinfo("Escolha uma legenda",
                                "Clique numa legenda da lista primeiro.")
            return
        if selection[0] == "separador-ingles":
            messagebox.showinfo(
                "Legendas em inglês",
                "As legendas em inglês ficam depois das em "
                "português. Clique numa legenda da lista.")
            return
        result = state["results"][int(selection[0])]
        video = video_var.get().strip()
        if not video:
            messagebox.showinfo(
                "Falta o vídeo",
                "Escolha o arquivo de vídeo para eu salvar a legenda "
                "ao lado dele, com o mesmo nome.")
            return
        parsed = current_parsed()
        result = dict(result)
        if result.get("season") is None:
            result["season"] = parsed.get("season")
            result["episode"] = parsed.get("episode")
        state["downloading"] = True
        status_var.set("Baixando legenda…")
        download_btn.configure(state="disabled")
        search_btn.configure(state="disabled")

        def worker():
            try:
                ext, data, inner = core.download_result(result, config)
                text = core.decode_subtitle_text(data)
                if "-->" not in text and "[Script Info]" not in text \
                        and "WEBVTT" not in text[:100]:
                    raise core.SourceError(
                        "A legenda baixada veio estranha, sem tempos.")
                dest = os.path.splitext(video)[0] + ".srt"
                if ext != ".srt":
                    dest = os.path.splitext(video)[0] + ext
                if os.path.exists(dest):
                    answer = {}
                    done_event = threading.Event()

                    def ask():
                        answer["yes"] = messagebox.askyesno(
                            "Já existe uma legenda",
                            "Já existe:\n%s\n\nQuer substituir?"
                            % os.path.basename(dest))
                        done_event.set()
                    root.after(0, ask)
                    done_event.wait()
                    if not answer.get("yes"):
                        def _cancelled():
                            state["downloading"] = False
                            status_var.set("Download cancelado.")
                            download_btn.configure(state="normal")
                            search_btn.configure(state="normal")
                        root.after(0, _cancelled)
                        return
                with open(dest, "wb") as f:
                    f.write(text.encode("utf-8"))
                log("Legenda salva: %s" % dest)
                root.after(0, lambda: finish_download(dest))
            except Exception as e:
                log("Não consegui baixar essa legenda: %s." % e)
                def _failed():
                    state["downloading"] = False
                    status_var.set("Não consegui baixar essa legenda. "
                                   "Veja o registro abaixo.")
                    download_btn.configure(state="normal")
                    search_btn.configure(state="normal")
                root.after(0, _failed)

        def finish_download(dest):
            state["downloading"] = False
            download_btn.configure(state="normal")
            search_btn.configure(state="normal")
            status_var.set("Legenda salva ao lado do vídeo ✔")
            try:
                import winsound
                winsound.PlaySound("SystemNotification",
                                   winsound.SND_ALIAS | winsound.SND_ASYNC)
            except Exception:
                pass
            popup = tk.Toplevel(root)
            popup.title("Legenda pronta!")
            popup.resizable(False, False)
            ttk.Label(popup, text="✔ Legenda baixada e salva:",
                      font=("Segoe UI", 11, "bold"),
                      padding=(16, 14, 16, 4)).pack(anchor="w")
            ttk.Label(popup, text=os.path.basename(dest),
                      padding=(16, 0, 16, 4)).pack(anchor="w")
            ttk.Label(popup, text="Na mesma pasta do vídeo, com o mesmo "
                                  "nome — o player reconhece sozinho.",
                      style="Sub.TLabel",
                      padding=(16, 0, 16, 10)).pack(anchor="w")
            btns = ttk.Frame(popup, padding=(16, 0, 16, 14))
            btns.pack(fill="x")

            def finish_popup():
                # Pedido do Carlos: baixando pela janela completa,
                # Fechar no pop-up fecha o aplicativo inteiro.
                # O download já terminou e a busca fica bloqueada
                # durante ele, então nada é interrompido.
                if popup_close_action(True) == "app":
                    root.destroy()
                else:
                    popup.destroy()

            def open_folder():
                open_folder_path(os.path.dirname(os.path.abspath(dest)))
                finish_popup()
            ttk.Button(btns, text="Abrir pasta",
                       command=open_folder).pack(side="left")
            close_btn = ttk.Button(btns, text="Fechar",
                                   command=finish_popup)
            close_btn.pack(side="left", padx=8)
            popup.protocol("WM_DELETE_WINDOW", finish_popup)
            popup.transient(root)
            popup.grab_set()
            popup.lift()
            popup.focus_force()
            # Gancho de teste automatizado (Wine): clica no Fechar
            # de verdade, para provar que o aplicativo encerra.
            if os.environ.get("ACHAR_LEGENDA_POPUP_FECHAR") == "1":
                try:
                    delay = int(os.environ.get(
                        "ACHAR_LEGENDA_POPUP_FECHAR_MS", "1200"))
                except ValueError:
                    delay = 1200
                root.after(max(100, delay), close_btn.invoke)

        threading.Thread(target=worker, daemon=True).start()

    search_btn.configure(command=do_search)
    download_btn.configure(command=do_download)
    tree.bind("<Double-1>", lambda _e: do_download())

    # ---------------------------------------------------------- fontes ---
    ttk.Label(tab_sources,
              text="Todas as plataformas da sua tabela. As automáticas "
                   "buscam aqui dentro; as outras abrem a busca já "
                   "preenchida no site.",
              style="Sub.TLabel", wraplength=900).pack(anchor="w",
                                                       pady=(0, 8))
    src_tree = ttk.Treeview(tab_sources,
                            columns=("fonte", "modo", "obs"),
                            show="headings", height=14)
    for col, text, width in [("fonte", "Plataforma", 190),
                             ("modo", "Como funciona aqui", 230),
                             ("obs", "Observação", 520)]:
        src_tree.heading(col, text=text)
        src_tree.column(col, width=width, anchor="w")
    for idx, src in enumerate(core.SOURCES):
        src_tree.insert("", "end", iid=str(idx),
                        values=(src["name"], src["mode"], src["note"]))
    src_tree.pack(fill="both", expand=True)

    def open_source():
        selection = src_tree.selection()
        if not selection:
            messagebox.showinfo("Escolha uma fonte",
                                "Clique numa plataforma da lista.")
            return
        src = core.SOURCES[int(selection[0])]
        url = core.source_search_url(src, current_parsed())
        log("Abrindo %s no navegador…" % src["name"])
        webbrowser.open(url)

    ttk.Button(tab_sources, text="Abrir busca no site escolhido",
               command=open_source).pack(anchor="w", pady=(10, 0))
    src_tree.bind("<Double-1>", lambda _e: open_source())

    # ----------------------------------------------------- configurações -
    ttk.Label(tab_config,
              text="Chaves de API (opcionais). O app já busca sem chave; "
                   "com a sua chave gratuita, OpenSubtitles, SubDL e "
                   "SubSource entram também pela API oficial, com "
                   "limites melhores. As chaves ficam só neste "
                   "computador, no arquivo de configuração do app.",
              style="Sub.TLabel", wraplength=900).pack(anchor="w",
                                                       pady=(0, 12))
    key_vars = {}
    for label, key, hint in [
            ("OpenSubtitles — Api-Key:", "opensubtitles_key",
             "opensubtitles.com > perfil > API Consumers"),
            ("SubDL — api_key:", "subdl_key",
             "subdl.com > painel da conta"),
            ("SubSource — API key:", "subsource_key",
             "subsource.net > perfil > API Key")]:
        row = ttk.Frame(tab_config)
        row.pack(fill="x", pady=5)
        ttk.Label(row, text=label, width=28).pack(side="left")
        var = tk.StringVar(value=config.get(key, ""))
        key_vars[key] = var
        ttk.Entry(row, textvariable=var, show="•").pack(
            side="left", fill="x", expand=True, padx=8)
        ttk.Label(row, text=hint, style="Sub.TLabel").pack(side="left")

    def save_keys():
        for key, var in key_vars.items():
            config[key] = var.get().strip()
        save_config(config)
        log("Chaves salvas neste computador.")
        messagebox.showinfo("Salvo", "Chaves salvas. Elas valem já na "
                                     "próxima busca.")

    ttk.Button(tab_config, text="Salvar chaves",
               command=save_keys).pack(anchor="w", pady=(12, 0))

    # ------------------------------------------------------------- ajuda -
    help_text = (
        "Como usar\n\n"
        "1. Clique com o botão direito no arquivo do filme/série.\n"
        "2. Passe o mouse em “Achar legenda” (no Windows 11, pode "
        "estar em “Mostrar mais opções”).\n"
        "3. Abre uma caixinha com as legendas em português "
        "disponíveis — as que mais combinam vêm primeiro. Na "
        "primeira vez pode demorar alguns segundos buscando; "
        "depois fica guardado por um tempo e abre rapidinho.\n"
        "4. Clique na legenda que quiser: ela baixa e é salva na "
        "mesma pasta do vídeo, com o mesmo nome + .srt. O player "
        "(VLC, MPC etc.) reconhece sozinho.\n"
        "5. Se quiser ver todas as opções, clique em “Abrir "
        "Achar Legenda completo” no fim da caixinha. Na janela "
        "completa, buscando em Português (Brasil), as legendas "
        "em inglês também aparecem — sempre no fim da lista, "
        "depois de todas as em português. Na caixinha e na "
        "pasta da série, continua só português.\n\n"
        "Legenda embutida no MKV: clique com o botão direito "
        "num arquivo .mkv e passe o mouse em “Extrair legenda "
        "embutida”, logo abaixo do “Achar legenda”. Abre uma "
        "caixinha com as legendas de dentro do vídeo (português "
        "primeiro) e você clica na que quiser extrair: ela sai "
        "como .srt do ladinho, com o mesmo nome. Legenda de "
        "imagem (tipo PGS) aparece marcada, mas não dá para "
        "transformar em texto. Se o MKV não tiver legenda "
        "embutida, a caixinha avisa e oferece buscar na "
        "internet. Também dá pelo botão “Extrair legenda "
        "embutida (MKV)” aqui nesta janela, com um MKV "
        "escolhido — esse tira a melhor em português.\n\n"
        "Pasta da série (temporada inteira): clique com o botão "
        "direito na pasta e escolha “Achar legenda”. Abre uma "
        "janelinha com os vídeos da pasta e das subpastas: quem "
        "já tem legenda vem desmarcado e quem não tem vem "
        "marcado. Aperte “Baixar legendas” e ele baixa a melhor "
        "legenda de cada vídeo marcado, um por um, salvando do "
        "ladinho de cada um. No fim ele mostra o resuminho de "
        "quantas baixou e quais ficaram sem. Também dá pelo "
        "botão “Escolher pasta” aqui nesta janela.\n\n"
        "Abrir o AcharLegenda.exe só instala/atualiza e fecha "
        "sozinho depois de um avisinho — é assim mesmo, o submenu "
        "continua funcionando no botão direito. Esta janela completa "
        "abre pelo “Abrir Achar Legenda completo” no fim da "
        "caixinha.\n\n"
        "Se o submenu não aparecer, volte aqui e clique em "
        "“Instalar submenu no botão direito”. Para tirar do menu, "
        "clique em “Remover submenu” aqui nesta janela.\n\n"
        "A busca é feita de três jeitos ao mesmo tempo: pela "
        "impressão digital do arquivo (um código tirado do "
        "comecinho e do finalzinho do vídeo — só o código é "
        "enviado, nunca o vídeo), pelo nome do arquivo "
        "literalmente como ele está escrito (ex.: "
        "Filme.2024.1080p.BluRay.x264-[YTS.GG]) e pelo título/ano. "
        "Se o OpenSubtitles reconhecer a impressão digital, a "
        "legenda feita para o seu arquivo exato vem no topo, com "
        "o selo “✔ igual ao seu arquivo”, e as outras opções "
        "continuam listadas embaixo. "
        "Se existir uma legenda igualzinha à edição do seu arquivo, "
        "ela vem primeiro, marcada com “✔ igual ao seu arquivo”; "
        "se não tiver, vêm as mais parecidas (mesma qualidade/"
        "fonte/grupo) e depois as outras do título — legenda da "
        "mesma versão costuma sincronizar melhor. Se o arquivo "
        "tiver só o nome, a busca é só pelo nome.\n\n"
        "Dicas: confira título, ano e episódio antes de buscar.\n\n"
        "Na aba Fontes estão as plataformas de legenda: as "
        "automáticas buscam aqui dentro; as demais abrem a busca "
        "preenchida no site (algumas pedem login ou têm anúncios — "
        "cuidado com botões falsos de download).\n\n"
        "Projeto inspirado no Legendas Brasil.")
    help_label = tk.Text(tab_help, font=("Segoe UI", 11), wrap="word",
                         relief="flat", background=root.cget("background"))
    help_label.insert("1.0", help_text)
    help_label.configure(state="disabled")
    help_label.pack(fill="both", expand=True)

    footer = ttk.Frame(root, padding=(16, 2, 16, 8))
    footer.pack(fill="x", side="bottom")
    ttk.Label(footer, text="Achar Legenda • josh2d",
              font=("Segoe UI", 8), foreground="#8a9aa0").pack(side="right")

    # Primeira vez/atualização: instala (ou migra para) o submenu.
    # Quem removeu o botão de propósito não é forçado de volta:
    # config com menu_removed, ou menu_installed=False já gravado
    # numa versão anterior sem nenhum item no menu.
    user_removed = bool(config.get("menu_removed")) or (
        config.get("menu_installed") is False
        and core.context_menu_status(MENU_DLL) is None
        and os.path.isfile(CONFIG_PATH))
    if user_removed and not config.get("menu_removed"):
        config["menu_removed"] = True
        save_config(config)
    if not user_removed and (not core.submenu_installed(MENU_DLL)
                             or not core.folder_menu_installed()
                             or core.extract_menu_installed()
                             or core.old_menu_present()):
        root.after(600, lambda: install_menu(show_msg=False))
    if video:
        set_video(video, auto_search=True)
    elif demo:
        set_video("Dune.Part.Two.2024.1080p.WEB-DL.x264-GRUPO.mkv",
                  auto_search=False)
    root.mainloop()


if __name__ == "__main__":
    sys.exit(main())
