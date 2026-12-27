/*
 * Achar Legenda - submenu do Explorer (igual ao NanaZip).
 *
 * Extensao COM classica (IShellExtInit + IContextMenu3), registrada
 * so no usuario atual (HKCU). NENHUMA rede acontece dentro desta DLL:
 * ao montar o menu ela dispara, escondido, o helper do proprio app
 * (AcharLegenda.exe + app.py --submenu-search), que busca e grava
 * um cache JSON em %LOCALAPPDATA%\BuscadorDeLegendas\cache\. Ao abrir
 * a caixinha (WM_INITMENUPOPUP), a DLL espera o cache com teto claro,
 * le os rotulos e popula o submenu. Clicar numa legenda dispara o
 * app em modo --download-cached (download fora do Explorer).
 */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <shlobj.h>
#include <shellapi.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

static const CLSID CLSID_BuscadorLegendasMenu = {
    0x7B3F2A91, 0x4C6D, 0x4E8A,
    {0x9F, 0x21, 0x5A, 0x8C, 0x3D, 0x6E, 0x1B, 0x47}};

#define CMD_TOP 0
#define CMD_SUB_FIRST 1
#define CMD_SUB_MAX 10
#define CMD_OPEN_FULL 11
#define CMD_STATUS 12
#define CMD_COUNT 20
#define CACHE_TTL_SECONDS 1800
#define WAIT_TIMEOUT_MS 19000

static HINSTANCE g_instance = NULL;
static LONG g_ref_count = 0;
static LONG g_lock_count = 0;

static const wchar_t *VIDEO_EXTS[] = {
    L".mkv", L".mp4", L".avi", L".mov", L".wmv",
    L".m4v", L".mpg", L".mpeg", L".ts", L".webm",
};
#define VIDEO_EXTS_COUNT (sizeof(VIDEO_EXTS) / sizeof(VIDEO_EXTS[0]))

typedef struct MenuObj {
    IShellExtInitVtbl *lpVtblInit;
    IContextMenu3Vtbl *lpVtblMenu;
    LONG ref;
    wchar_t file[MAX_PATH * 2];
    wchar_t install_dir[MAX_PATH * 2];
    wchar_t cache_path[MAX_PATH * 2];
    HMENU submenu;
    HBITMAP bitmap;
    UINT id_first;
    BOOL populated;
    BOOL cache_was_fresh;
    BOOL helper_failed;
    HANDLE helper_process;
    FILETIME helper_start;
    int item_count;
} MenuObj;

static MenuObj *obj_from_menu(IContextMenu3 *self) {
    return (MenuObj *)((char *)self - offsetof(MenuObj, lpVtblMenu));
}

/* ------------------------------------------------------------ util ----- */
static void copy_wide(wchar_t *dest, size_t capacity, const wchar_t *src) {
    if (!dest || capacity == 0) return;
    if (!src) src = L"";
    wcsncpy(dest, src, capacity - 1);
    dest[capacity - 1] = L'\0';
}

static BOOL has_video_extension(const wchar_t *path) {
    const wchar_t *dot = wcsrchr(path, L'.');
    if (!dot) return FALSE;
    for (size_t i = 0; i < VIDEO_EXTS_COUNT; i++) {
        if (_wcsicmp(dot, VIDEO_EXTS[i]) == 0) return TRUE;
    }
    return FALSE;
}

static uint64_t fnv1a64(const unsigned char *data, size_t len) {
    uint64_t h = 0xCBF29CE484222325ULL;
    for (size_t i = 0; i < len; i++) {
        h ^= data[i];
        h *= 0x100000001B3ULL;
    }
    return h;
}

/* Mesmo calculo do Python: FNV-1a de "<caminho>|pt-BR|cache-v9"
   em UTF-8. O v8 (v1.2.8) faz cache
   de versao anterior nao ser reaproveitado. */
static void compute_cache_path(MenuObj *obj) {
    wchar_t key[MAX_PATH * 2 + 16];
    _snwprintf(key, sizeof(key) / sizeof(wchar_t),
               L"%s|pt-BR|cache-v9", obj->file);
    int needed = WideCharToMultiByte(CP_UTF8, 0, key, -1, NULL, 0,
                                     NULL, NULL);
    char *utf8 = (char *)malloc(needed > 0 ? needed : 1);
    uint64_t hash = 0;
    if (utf8 && needed > 0) {
        WideCharToMultiByte(CP_UTF8, 0, key, -1, utf8, needed, NULL, NULL);
        hash = fnv1a64((unsigned char *)utf8, strlen(utf8));
    }
    free(utf8);
    _snwprintf(obj->cache_path, sizeof(obj->cache_path) / sizeof(wchar_t),
               L"%s\\cache\\submenu-v9-%016llx.json", obj->install_dir,
               (unsigned long long)hash);
}

static void derive_install_dir(MenuObj *obj) {
    wchar_t dll_path[MAX_PATH * 2];
    obj->install_dir[0] = L'\0';
    if (!GetModuleFileNameW(g_instance, dll_path,
                            sizeof(dll_path) / sizeof(wchar_t)))
        return;
    /* ...\BuscadorDeLegendas\app\AcharLegendaMenu-1.2.8.dll */
    wchar_t *slash = wcsrchr(dll_path, L'\\');
    if (slash) *slash = L'\0';              /* ...\app */
    slash = wcsrchr(dll_path, L'\\');
    if (slash) *slash = L'\0';              /* ...\BuscadorDeLegendas */
    copy_wide(obj->install_dir,
              sizeof(obj->install_dir) / sizeof(wchar_t), dll_path);
}

static void append_quoted_arg(wchar_t *command, size_t capacity,
                              const wchar_t *arg) {
    size_t len = wcslen(command);
    if (len + 4 >= capacity) return;
    command[len++] = L' ';
    command[len++] = L'"';
    int backslashes = 0;
    for (const wchar_t *p = arg; *p; p++) {
        if (*p == L'\\') { backslashes++; continue; }
        if (*p == L'"') {
            for (int i = 0; i < backslashes * 2 + 1 && len + 2 < capacity; i++)
                command[len++] = L'\\';
            if (len + 2 < capacity) command[len++] = L'"';
        } else {
            for (int i = 0; i < backslashes && len + 2 < capacity; i++)
                command[len++] = L'\\';
            if (len + 2 < capacity) command[len++] = *p;
        }
        backslashes = 0;
    }
    for (int i = 0; i < backslashes * 2 && len + 2 < capacity; i++)
        command[len++] = L'\\';
    if (len + 2 < capacity) command[len++] = L'"';
    command[len] = L'\0';
}

/* Dispara o app escondido (sem CMD). Devolve o handle do processo
   ou NULL. Quem chama fecha o handle. */
static HANDLE spawn_app(MenuObj *obj, const wchar_t *mode,
                        const wchar_t *arg1, const wchar_t *arg2) {
    /* Processo do app com nome proprio p/ Gerenciador de Tarefas;
       pythonw.exe embutido de reserva se ele faltar. */
    wchar_t pythonw[MAX_PATH * 2], fallback[MAX_PATH * 2];
    wchar_t app_py[MAX_PATH * 2];
    _snwprintf(pythonw, sizeof(pythonw) / sizeof(wchar_t),
               L"%s\\python\\AcharLegenda.exe", obj->install_dir);
    _snwprintf(fallback, sizeof(fallback) / sizeof(wchar_t),
               L"%s\\python\\pythonw.exe", obj->install_dir);
    _snwprintf(app_py, sizeof(app_py) / sizeof(wchar_t),
               L"%s\\app\\app.py", obj->install_dir);
    /* Nome bonito primeiro; se o Windows/antivirus bloquear ele
       (aconteceu na v1.2.2), usa o pythonw.exe de reserva para a
       caixinha continuar funcionando. */
    const wchar_t *candidates[2] = {pythonw, fallback};
    for (int attempt = 0; attempt < 2; attempt++) {
        if (GetFileAttributesW(candidates[attempt]) ==
            INVALID_FILE_ATTRIBUTES)
            continue;
        wchar_t command[MAX_PATH * 8];
        _snwprintf(command, sizeof(command) / sizeof(wchar_t),
                   L"\"%s\" \"%s\"", candidates[attempt], app_py);
        size_t capacity = sizeof(command) / sizeof(wchar_t);
        if (mode) append_quoted_arg(command, capacity, mode);
        if (arg1) append_quoted_arg(command, capacity, arg1);
        if (arg2) append_quoted_arg(command, capacity, arg2);
        STARTUPINFOW startup;
        memset(&startup, 0, sizeof(startup));
        startup.cb = sizeof(startup);
        PROCESS_INFORMATION process;
        memset(&process, 0, sizeof(process));
        if (CreateProcessW(NULL, command, NULL, NULL, FALSE,
                           CREATE_NO_WINDOW, NULL, obj->install_dir,
                           &startup, &process)) {
            CloseHandle(process.hThread);
            return process.hProcess;
        }
    }
    return NULL;
}

static BOOL file_mtime(const wchar_t *path, FILETIME *out) {
    WIN32_FILE_ATTRIBUTE_DATA data;
    if (!GetFileAttributesExW(path, GetFileExInfoStandard, &data))
        return FALSE;
    if (data.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) return FALSE;
    if (out) *out = data.ftLastWriteTime;
    return TRUE;
}

static BOOL cache_is_fresh(MenuObj *obj) {
    FILETIME mtime;
    if (!file_mtime(obj->cache_path, &mtime)) return FALSE;
    FILETIME now;
    GetSystemTimeAsFileTime(&now);
    ULARGE_INTEGER a, b;
    a.LowPart = mtime.dwLowDateTime; a.HighPart = mtime.dwHighDateTime;
    b.LowPart = now.dwLowDateTime; b.HighPart = now.dwHighDateTime;
    if (b.QuadPart < a.QuadPart) return TRUE; /* relogio andou p/ tras */
    uint64_t age_seconds = (b.QuadPart - a.QuadPart) / 10000000ULL;
    return age_seconds <= CACHE_TTL_SECONDS;
}

/* ------------------------------------------------------- cache JSON ---- */
/* Le o cache e devolve o texto em wide chars (malloc) ou NULL. */
static wchar_t *read_cache_text(MenuObj *obj) {
    HANDLE file = CreateFileW(obj->cache_path, GENERIC_READ,
                              FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                              OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return NULL;
    LARGE_INTEGER size;
    if (!GetFileSizeEx(file, &size) || size.QuadPart <= 0 ||
        size.QuadPart > 4 * 1024 * 1024) {
        CloseHandle(file);
        return NULL;
    }
    char *buffer = (char *)malloc((size_t)size.QuadPart + 1);
    if (!buffer) { CloseHandle(file); return NULL; }
    DWORD read = 0;
    BOOL ok = ReadFile(file, buffer, (DWORD)size.QuadPart, &read, NULL);
    CloseHandle(file);
    if (!ok || read == 0) { free(buffer); return NULL; }
    buffer[read] = '\0';
    int needed = MultiByteToWideChar(CP_UTF8, 0, buffer, -1, NULL, 0);
    wchar_t *wide = (wchar_t *)malloc(sizeof(wchar_t) * (needed + 1));
    if (wide && needed > 0)
        MultiByteToWideChar(CP_UTF8, 0, buffer, -1, wide, needed + 1);
    free(buffer);
    return wide;
}

/* Extrai o valor string de "chave": "valor" a partir de pos.
   Devolve ponteiro logo apos o valor, ou NULL. */
static const wchar_t *json_string_value(const wchar_t *pos,
                                        wchar_t *out, size_t capacity) {
    if (!pos) return NULL;
    const wchar_t *colon = wcschr(pos, L':');
    if (!colon) return NULL;
    const wchar_t *p = colon + 1;
    while (*p == L' ' || *p == L'\t' || *p == L'\n' || *p == L'\r') p++;
    if (*p != L'"') return NULL;
    p++;
    size_t len = 0;
    while (*p && *p != L'"') {
        wchar_t ch = *p++;
        if (ch == L'\\' && *p) {
            wchar_t esc = *p++;
            switch (esc) {
                case L'n': ch = L'\n'; break;
                case L't': ch = L'\t'; break;
                case L'r': ch = L'\r'; break;
                case L'b': ch = L'\b'; break;
                case L'f': ch = L'\f'; break;
                case L'u': {
                    unsigned code = 0;
                    for (int i = 0; i < 4 && *p; i++, p++) {
                        code <<= 4;
                        if (*p >= L'0' && *p <= L'9') code += *p - L'0';
                        else if (*p >= L'a' && *p <= L'f')
                            code += *p - L'a' + 10;
                        else if (*p >= L'A' && *p <= L'F')
                            code += *p - L'A' + 10;
                    }
                    /* Par surrogate: junta se vier o segundo \u. */
                    if (code >= 0xD800 && code <= 0xDBFF &&
                        p[0] == L'\\' && p[1] == L'u') {
                        unsigned low = 0;
                        const wchar_t *q = p + 2;
                        for (int i = 0; i < 4 && *q; i++, q++) {
                            low <<= 4;
                            if (*q >= L'0' && *q <= L'9') low += *q - L'0';
                            else if (*q >= L'a' && *q <= L'f')
                                low += *q - L'a' + 10;
                            else if (*q >= L'A' && *q <= L'F')
                                low += *q - L'A' + 10;
                        }
                        if (low >= 0xDC00 && low <= 0xDFFF) {
                            /* Fora do BMP: usa o par surrogate cru. */
                            if (len + 2 < capacity) {
                                out[len++] = (wchar_t)code;
                                out[len++] = (wchar_t)low;
                            }
                            p = q;
                            continue;
                        }
                    }
                    ch = (wchar_t)code;
                    break;
                }
                default: ch = esc; break; /* \" \\ \/ */
            }
        }
        if (len + 1 < capacity) out[len++] = ch;
    }
    if (capacity) out[len < capacity ? len : capacity - 1] = L'\0';
    return *p == L'"' ? p + 1 : NULL;
}

typedef struct SubmenuCache {
    wchar_t status[32];
    wchar_t labels[CMD_SUB_MAX][256];
    int count;
    BOOL valid;
} SubmenuCache;

static BOOL parse_cache(MenuObj *obj, SubmenuCache *out) {
    memset(out, 0, sizeof(*out));
    wchar_t *text = read_cache_text(obj);
    if (!text) return FALSE;
    const wchar_t *status_pos = wcsstr(text, L"\"status\"");
    if (!status_pos ||
        !json_string_value(status_pos, out->status,
                           sizeof(out->status) / sizeof(wchar_t))) {
        free(text);
        return FALSE;
    }
    const wchar_t *pos = text;
    while (out->count < CMD_SUB_MAX) {
        pos = wcsstr(pos, L"\"label\"");
        if (!pos) break;
        const wchar_t *next = json_string_value(
            pos, out->labels[out->count],
            sizeof(out->labels[0]) / sizeof(wchar_t));
        if (!next) break;
        if (out->labels[out->count][0]) out->count++;
        pos = next;
    }
    out->valid = TRUE;
    free(text);
    return TRUE;
}

static void clear_menu(HMENU menu) {
    while (GetMenuItemCount(menu) > 0)
        DeleteMenu(menu, 0, MF_BYPOSITION);
}

static void add_status_and_open(MenuObj *obj, const wchar_t *status) {
    AppendMenuW(obj->submenu, MF_STRING | MF_GRAYED,
                obj->id_first + CMD_STATUS, status);
    AppendMenuW(obj->submenu, MF_SEPARATOR, 0, NULL);
    AppendMenuW(obj->submenu, MF_STRING, obj->id_first + CMD_OPEN_FULL,
                L"Abrir Achar Legenda completo");
}

/* Espera o helper/cache (teto claro) e popula a caixinha. */
static void populate_submenu(MenuObj *obj) {
    if (obj->populated || !obj->submenu) return;
    obj->populated = TRUE;
    SubmenuCache data;
    BOOL have = FALSE;
    BOOL timed_out = FALSE;
    if (obj->cache_was_fresh) {
        have = parse_cache(obj, &data);
    } else if (!obj->helper_failed) {
        ULONGLONG deadline = GetTickCount64() + WAIT_TIMEOUT_MS;
        for (;;) {
            FILETIME mtime;
            if (file_mtime(obj->cache_path, &mtime) &&
                CompareFileTime(&mtime, &obj->helper_start) >= 0 &&
                parse_cache(obj, &data)) {
                have = TRUE;
                break;
            }
            if (obj->helper_process &&
                WaitForSingleObject(obj->helper_process, 0) ==
                    WAIT_OBJECT_0) {
                /* Helper terminou: ultima chance de ler o cache. */
                if (file_mtime(obj->cache_path, &mtime) &&
                    CompareFileTime(&mtime, &obj->helper_start) >= 0)
                    have = parse_cache(obj, &data);
                break;
            }
            if (GetTickCount64() >= deadline) {
                timed_out = TRUE;
                break;
            }
            Sleep(100);
        }
    }
    clear_menu(obj->submenu);
    obj->item_count = 0;
    if (have && data.count > 0) {
        for (int i = 0; i < data.count; i++) {
            AppendMenuW(obj->submenu, MF_STRING,
                        obj->id_first + CMD_SUB_FIRST + i, data.labels[i]);
        }
        obj->item_count = data.count;
        AppendMenuW(obj->submenu, MF_SEPARATOR, 0, NULL);
        AppendMenuW(obj->submenu, MF_STRING,
                    obj->id_first + CMD_OPEN_FULL,
                    L"Abrir Achar Legenda completo");
    } else if (have && wcscmp(data.status, L"empty") == 0) {
        /* Buscou e nao achou: nao e erro. */
        add_status_and_open(
            obj, L"Nenhuma legenda em português encontrada");
    } else if (have && wcscmp(data.status, L"timeout") == 0) {
        add_status_and_open(obj, L"Demorou demais para buscar");
    } else if (timed_out) {
        add_status_and_open(obj, L"Demorou demais para buscar");
    } else {
        add_status_and_open(obj, L"Não consegui buscar agora");
    }
}

/* ------------------------------------------------- logo no menu ------ */
/* Converte o icone da logo num bitmap 32bpp com alfa (premultiplicado),
   do tamanho que o menu usa, para ficar a esquerda do texto igual ao
   VLC/NanaZip. O icone vem embutido na DLL (recurso 1); se faltar,
   tenta o icon.ico da pasta do app. */
static HBITMAP create_menu_bitmap(MenuObj *obj) {
    int cx = GetSystemMetrics(SM_CXMENUCHECK);
    int cy = GetSystemMetrics(SM_CYMENUCHECK);
    if (cx <= 0) cx = 16;
    if (cy <= 0) cy = 16;
    HICON icon = (HICON)LoadImageW(g_instance, MAKEINTRESOURCEW(1),
                                   IMAGE_ICON, cx, cy, LR_DEFAULTCOLOR);
    if (!icon && obj->install_dir[0]) {
        wchar_t icon_path[MAX_PATH * 2];
        _snwprintf(icon_path, sizeof(icon_path) / sizeof(wchar_t),
                   L"%s\\app\\icon.ico", obj->install_dir);
        icon = (HICON)LoadImageW(NULL, icon_path, IMAGE_ICON, cx, cy,
                                 LR_LOADFROMFILE | LR_DEFAULTCOLOR);
    }
    if (!icon) return NULL;

    BITMAPINFO info;
    memset(&info, 0, sizeof(info));
    info.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    info.bmiHeader.biWidth = cx;
    info.bmiHeader.biHeight = -cy; /* top-down */
    info.bmiHeader.biPlanes = 1;
    info.bmiHeader.biBitCount = 32;
    info.bmiHeader.biCompression = BI_RGB;
    void *bits = NULL;
    HBITMAP bitmap = CreateDIBSection(NULL, &info, DIB_RGB_COLORS,
                                      &bits, NULL, 0);
    if (!bitmap || !bits) {
        if (bitmap) DeleteObject(bitmap);
        DestroyIcon(icon);
        return NULL;
    }
    memset(bits, 0, (size_t)cx * cy * 4);
    HDC screen = GetDC(NULL);
    HDC dc = CreateCompatibleDC(screen);
    HGDIOBJ old = SelectObject(dc, bitmap);
    DrawIconEx(dc, 0, 0, icon, cx, cy, 0, NULL, DI_NORMAL);
    SelectObject(dc, old);
    DeleteDC(dc);
    if (screen) ReleaseDC(NULL, screen);
    DestroyIcon(icon);

    /* Garante alfa premultiplicado (o que o menu espera). Se o desenho
       nao gravou alfa nenhum, usa o RGB como mascara de opacidade. */
    unsigned char *px = (unsigned char *)bits;
    BOOL any_alpha = FALSE;
    for (int i = 0; i < cx * cy; i++) {
        if (px[i * 4 + 3] != 0) { any_alpha = TRUE; break; }
    }
    for (int i = 0; i < cx * cy; i++) {
        unsigned char *p = px + i * 4; /* BGRA */
        if (!any_alpha) {
            p[3] = (p[0] || p[1] || p[2]) ? 255 : 0;
        } else if (p[3] > 0 && p[3] < 255 &&
                   (p[0] > p[3] || p[1] > p[3] || p[2] > p[3])) {
            p[0] = (unsigned char)(p[0] * p[3] / 255);
            p[1] = (unsigned char)(p[1] * p[3] / 255);
            p[2] = (unsigned char)(p[2] * p[3] / 255);
        }
    }
    return bitmap;
}

/* --------------------------------------------------------- objeto ------ */
static HRESULT WINAPI Menu_QueryInterface(void *self, REFIID riid,
                                          void **ppv);
static ULONG WINAPI Menu_AddRef(void *self);
static ULONG WINAPI Menu_Release(void *self);

static HRESULT WINAPI Init_QueryInterface(IShellExtInit *self, REFIID riid,
                                          void **ppv) {
    return Menu_QueryInterface(self, riid, ppv);
}
static ULONG WINAPI Init_AddRef(IShellExtInit *self) {
    return Menu_AddRef(self);
}
static ULONG WINAPI Init_Release(IShellExtInit *self) {
    return Menu_Release(self);
}

static HRESULT WINAPI Init_Initialize(IShellExtInit *self,
                                      LPCITEMIDLIST folder,
                                      IDataObject *data,
                                      HKEY prog_id) {
    (void)folder; (void)prog_id;
    MenuObj *obj = (MenuObj *)self;
    obj->file[0] = L'\0';
    if (!data) return E_INVALIDARG;
    FORMATETC format = {CF_HDROP, NULL, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
    STGMEDIUM medium;
    memset(&medium, 0, sizeof(medium));
    if (FAILED(IDataObject_GetData(data, &format, &medium)))
        return E_FAIL;
    HDROP drop = (HDROP)GlobalLock(medium.hGlobal);
    if (drop) {
        UINT count = DragQueryFileW(drop, 0xFFFFFFFF, NULL, 0);
        if (count == 1) {
            wchar_t path[MAX_PATH * 2];
            if (DragQueryFileW(drop, 0, path,
                               sizeof(path) / sizeof(wchar_t)) &&
                has_video_extension(path)) {
                copy_wide(obj->file,
                          sizeof(obj->file) / sizeof(wchar_t), path);
            }
        }
        GlobalUnlock(medium.hGlobal);
    }
    ReleaseStgMedium(&medium);
    derive_install_dir(obj);
    if (obj->file[0]) compute_cache_path(obj);
    return S_OK;
}

static IShellExtInitVtbl g_init_vtbl = {
    Init_QueryInterface, Init_AddRef, Init_Release, Init_Initialize,
};

static HRESULT WINAPI Ctx_QueryInterface(IContextMenu3 *self, REFIID riid,
                                         void **ppv) {
    return Menu_QueryInterface(obj_from_menu(self), riid, ppv);
}
static ULONG WINAPI Ctx_AddRef(IContextMenu3 *self) {
    return Menu_AddRef(obj_from_menu(self));
}
static ULONG WINAPI Ctx_Release(IContextMenu3 *self) {
    return Menu_Release(obj_from_menu(self));
}

static HRESULT WINAPI Ctx_QueryContextMenu(IContextMenu3 *self,
                                           HMENU menu, UINT index,
                                           UINT id_first, UINT id_last,
                                           UINT flags) {
    MenuObj *obj = obj_from_menu(self);
    if (!obj->file[0] || (flags & CMF_DEFAULTONLY)) return S_OK;
    if (id_last - id_first + 1 < CMD_COUNT) return S_OK;
    obj->id_first = id_first;
    obj->populated = FALSE;
    obj->item_count = 0;
    obj->submenu = CreatePopupMenu();
    if (!obj->submenu) return E_OUTOFMEMORY;
    AppendMenuW(obj->submenu, MF_STRING | MF_GRAYED,
                id_first + CMD_STATUS, L"Buscando legendas…");
    if (!InsertMenuW(menu, index, MF_BYPOSITION | MF_POPUP | MF_STRING,
                     (UINT_PTR)obj->submenu, L"Achar legenda")) {
        DestroyMenu(obj->submenu);
        obj->submenu = NULL;
        return E_FAIL;
    }
    /* Logo a esquerda do texto, igual ao VLC/NanaZip. */
    if (!obj->bitmap) obj->bitmap = create_menu_bitmap(obj);
    if (obj->bitmap) {
        MENUITEMINFOW item;
        memset(&item, 0, sizeof(item));
        item.cbSize = sizeof(item);
        item.fMask = MIIM_BITMAP;
        item.hbmpItem = obj->bitmap;
        SetMenuItemInfoW(menu, index, TRUE, &item);
    }
    /* Dispara a busca escondida ja, para a caixinha abrir pronta. */
    obj->cache_was_fresh = cache_is_fresh(obj);
    obj->helper_failed = FALSE;
    if (obj->helper_process) {
        CloseHandle(obj->helper_process);
        obj->helper_process = NULL;
    }
    if (!obj->cache_was_fresh) {
        GetSystemTimeAsFileTime(&obj->helper_start);
        /* Margem de 2s para diferenca de relogio/mtime. */
        ULARGE_INTEGER t;
        t.LowPart = obj->helper_start.dwLowDateTime;
        t.HighPart = obj->helper_start.dwHighDateTime;
        t.QuadPart -= 2ULL * 10000000ULL;
        obj->helper_start.dwLowDateTime = t.LowPart;
        obj->helper_start.dwHighDateTime = t.HighPart;
        obj->helper_process = spawn_app(
            obj, L"--submenu-search", obj->file, NULL);
        if (!obj->helper_process) obj->helper_failed = TRUE;
    }
    return MAKE_HRESULT(SEVERITY_SUCCESS, 0, CMD_COUNT);
}

static HRESULT WINAPI Ctx_InvokeCommand(IContextMenu3 *self,
                                        LPCMINVOKECOMMANDINFO info) {
    MenuObj *obj = obj_from_menu(self);
    if (!info || HIWORD((DWORD_PTR)info->lpVerb) != 0) return E_FAIL;
    UINT offset = LOWORD((DWORD_PTR)info->lpVerb);
    HANDLE process = NULL;
    if (offset >= CMD_SUB_FIRST &&
        offset < CMD_SUB_FIRST + CMD_SUB_MAX &&
        (int)(offset - CMD_SUB_FIRST) < obj->item_count) {
        wchar_t index_text[16];
        _snwprintf(index_text, sizeof(index_text) / sizeof(wchar_t),
                   L"%u", offset - CMD_SUB_FIRST);
        process = spawn_app(obj, L"--download-cached",
                            obj->cache_path, index_text);
    } else if (offset == CMD_OPEN_FULL || offset == CMD_TOP) {
        process = spawn_app(obj, L"--gui", obj->file, NULL);
    } else {
        return E_INVALIDARG;
    }
    if (!process) return E_FAIL;
    CloseHandle(process);
    return S_OK;
}

static HRESULT WINAPI Ctx_GetCommandString(IContextMenu3 *self,
                                           UINT_PTR id, UINT flags,
                                           UINT *reserved, LPSTR name,
                                           UINT capacity) {
    (void)self; (void)reserved;
    const wchar_t *verb = NULL;
    const wchar_t *help = NULL;
    if (id == CMD_TOP) {
        verb = L"acharlegenda";
        help = L"Busca legendas em português para este vídeo";
    } else if (id == CMD_OPEN_FULL) {
        verb = L"acharlegendacompleto";
        help = L"Abre o Achar Legenda completo";
    } else if (id >= CMD_SUB_FIRST && id < CMD_SUB_FIRST + CMD_SUB_MAX) {
        verb = L"baixarlegenda";
        help = L"Baixa esta legenda ao lado do vídeo";
    } else {
        return E_INVALIDARG;
    }
    if (flags == GCS_VERBW || flags == GCS_HELPTEXTW) {
        const wchar_t *text = flags == GCS_VERBW ? verb : help;
        if (!name || capacity == 0) return E_INVALIDARG;
        wcsncpy((wchar_t *)name, text, capacity - 1);
        ((wchar_t *)name)[capacity - 1] = L'\0';
        return S_OK;
    }
    if (flags == GCS_VERBA || flags == GCS_HELPTEXTA) {
        const wchar_t *text = flags == GCS_VERBA ? verb : help;
        if (!name || capacity == 0) return E_INVALIDARG;
        WideCharToMultiByte(CP_ACP, 0, text, -1, name, capacity,
                            NULL, NULL);
        return S_OK;
    }
    return E_NOTIMPL;
}

static HRESULT WINAPI Ctx_HandleMenuMsg(IContextMenu3 *self, UINT msg,
                                        WPARAM wp, LPARAM lp) {
    MenuObj *obj = obj_from_menu(self);
    if (msg == WM_INITMENUPOPUP && (HMENU)wp == obj->submenu)
        populate_submenu(obj);
    (void)lp;
    return S_OK;
}

static HRESULT WINAPI Ctx_HandleMenuMsg2(IContextMenu3 *self, UINT msg,
                                         WPARAM wp, LPARAM lp,
                                         LRESULT *result) {
    MenuObj *obj = obj_from_menu(self);
    if (msg == WM_INITMENUPOPUP && (HMENU)wp == obj->submenu)
        populate_submenu(obj);
    if (result) *result = 0;
    (void)lp;
    return S_OK;
}

static IContextMenu3Vtbl g_menu_vtbl = {
    Ctx_QueryInterface, Ctx_AddRef, Ctx_Release,
    Ctx_QueryContextMenu, Ctx_InvokeCommand, Ctx_GetCommandString,
    Ctx_HandleMenuMsg, Ctx_HandleMenuMsg2,
};

static HRESULT WINAPI Menu_QueryInterface(void *self, REFIID riid,
                                          void **ppv) {
    MenuObj *obj = (MenuObj *)self;
    if (!ppv) return E_POINTER;
    *ppv = NULL;
    if (IsEqualIID(riid, &IID_IUnknown) ||
        IsEqualIID(riid, &IID_IShellExtInit)) {
        *ppv = &obj->lpVtblInit;
    } else if (IsEqualIID(riid, &IID_IContextMenu) ||
               IsEqualIID(riid, &IID_IContextMenu2) ||
               IsEqualIID(riid, &IID_IContextMenu3)) {
        *ppv = &obj->lpVtblMenu;
    } else {
        return E_NOINTERFACE;
    }
    Menu_AddRef(obj);
    return S_OK;
}

static ULONG WINAPI Menu_AddRef(void *self) {
    MenuObj *obj = (MenuObj *)self;
    return (ULONG)InterlockedIncrement(&obj->ref);
}

static ULONG WINAPI Menu_Release(void *self) {
    MenuObj *obj = (MenuObj *)self;
    LONG ref = InterlockedDecrement(&obj->ref);
    if (ref == 0) {
        if (obj->helper_process) CloseHandle(obj->helper_process);
        if (obj->bitmap) DeleteObject(obj->bitmap);
        /* O submenu pertence ao menu do Explorer depois de inserido;
           nao destruir aqui (seria destruicao dupla). */
        free(obj);
        InterlockedDecrement(&g_ref_count);
    }
    return (ULONG)ref;
}

/* ---------------------------------------------------- class factory ---- */
typedef struct FactoryObj {
    IClassFactoryVtbl *lpVtbl;
    LONG ref;
} FactoryObj;

static HRESULT WINAPI Factory_QueryInterface(IClassFactory *self,
                                             REFIID riid, void **ppv) {
    if (!ppv) return E_POINTER;
    *ppv = NULL;
    if (IsEqualIID(riid, &IID_IUnknown) ||
        IsEqualIID(riid, &IID_IClassFactory)) {
        *ppv = self;
        IClassFactory_AddRef(self);
        return S_OK;
    }
    return E_NOINTERFACE;
}
static ULONG WINAPI Factory_AddRef(IClassFactory *self) {
    FactoryObj *obj = (FactoryObj *)self;
    return (ULONG)InterlockedIncrement(&obj->ref);
}
static ULONG WINAPI Factory_Release(IClassFactory *self) {
    FactoryObj *obj = (FactoryObj *)self;
    LONG ref = InterlockedDecrement(&obj->ref);
    if (ref == 0) {
        free(obj);
        InterlockedDecrement(&g_ref_count);
    }
    return (ULONG)ref;
}
static HRESULT WINAPI Factory_CreateInstance(IClassFactory *self,
                                             IUnknown *outer, REFIID riid,
                                             void **ppv) {
    (void)self;
    if (!ppv) return E_POINTER;
    *ppv = NULL;
    if (outer) return CLASS_E_NOAGGREGATION;
    MenuObj *obj = (MenuObj *)calloc(1, sizeof(MenuObj));
    if (!obj) return E_OUTOFMEMORY;
    obj->lpVtblInit = &g_init_vtbl;
    obj->lpVtblMenu = &g_menu_vtbl;
    obj->ref = 1;
    InterlockedIncrement(&g_ref_count);
    HRESULT hr = Menu_QueryInterface(obj, riid, ppv);
    Menu_Release(obj); /* solta a referencia inicial */
    return hr;
}
static HRESULT WINAPI Factory_LockServer(IClassFactory *self, BOOL lock) {
    (void)self;
    if (lock) InterlockedIncrement(&g_lock_count);
    else InterlockedDecrement(&g_lock_count);
    return S_OK;
}
static IClassFactoryVtbl g_factory_vtbl = {
    Factory_QueryInterface, Factory_AddRef, Factory_Release,
    Factory_CreateInstance, Factory_LockServer,
};

/* -------------------------------------------------------- registro ----- */
static BOOL write_reg_value(const wchar_t *key_path, const wchar_t *name,
                            const wchar_t *value) {
    HKEY key;
    if (RegCreateKeyExW(HKEY_CURRENT_USER, key_path, 0, NULL, 0,
                        KEY_WRITE, NULL, &key, NULL) != ERROR_SUCCESS)
        return FALSE;
    LONG rc = RegSetValueExW(
        key, name, 0, REG_SZ, (const BYTE *)value,
        (DWORD)((wcslen(value) + 1) * sizeof(wchar_t)));
    RegCloseKey(key);
    return rc == ERROR_SUCCESS;
}

static void delete_reg_tree(const wchar_t *key_path) {
    HKEY key;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, key_path, 0,
                      KEY_READ | KEY_WRITE, &key) != ERROR_SUCCESS)
        return;
    wchar_t sub[256];
    DWORD sub_len = sizeof(sub) / sizeof(wchar_t);
    while (RegEnumKeyExW(key, 0, sub, &sub_len, NULL, NULL, NULL,
                         NULL) == ERROR_SUCCESS) {
        wchar_t child[MAX_PATH * 2];
        _snwprintf(child, sizeof(child) / sizeof(wchar_t), L"%s\\%s",
                   key_path, sub);
        RegCloseKey(key);
        delete_reg_tree(child);
        if (RegOpenKeyExW(HKEY_CURRENT_USER, key_path, 0,
                          KEY_READ | KEY_WRITE, &key) != ERROR_SUCCESS)
            return;
        sub_len = sizeof(sub) / sizeof(wchar_t);
    }
    RegCloseKey(key);
    RegDeleteKeyW(HKEY_CURRENT_USER, key_path);
}

#define CLSID_TEXT L"{7B3F2A91-4C6D-4E8A-9F21-5A8C3D6E1B47}"

STDAPI DllRegisterServer(void) {
    wchar_t dll_path[MAX_PATH * 2];
    if (!GetModuleFileNameW(g_instance, dll_path,
                            sizeof(dll_path) / sizeof(wchar_t)))
        return E_FAIL;
    BOOL ok = TRUE;
    ok = write_reg_value(L"Software\\Classes\\CLSID\\" CLSID_TEXT,
                         L"", L"Achar Legenda") && ok;
    ok = write_reg_value(
             L"Software\\Classes\\CLSID\\" CLSID_TEXT L"\\InprocServer32",
             L"", dll_path) && ok;
    ok = write_reg_value(
             L"Software\\Classes\\CLSID\\" CLSID_TEXT L"\\InprocServer32",
             L"ThreadingModel", L"Apartment") && ok;
    for (size_t i = 0; i < VIDEO_EXTS_COUNT; i++) {
        wchar_t key_path[MAX_PATH * 2];
        _snwprintf(key_path, sizeof(key_path) / sizeof(wchar_t),
                   L"Software\\Classes\\SystemFileAssociations\\%s\\"
                   L"shellex\\ContextMenuHandlers\\AcharLegenda",
                   VIDEO_EXTS[i]);
        ok = write_reg_value(key_path, L"", CLSID_TEXT) && ok;
    }
    return ok ? S_OK : E_FAIL;
}

STDAPI DllUnregisterServer(void) {
    static const wchar_t *handlers[] = {
        L"AcharLegenda", L"BuscadorDeLegendas", /* nome antigo */
    };
    for (size_t h = 0; h < sizeof(handlers) / sizeof(handlers[0]); h++) {
        for (size_t i = 0; i < VIDEO_EXTS_COUNT; i++) {
            wchar_t key_path[MAX_PATH * 2];
            _snwprintf(key_path, sizeof(key_path) / sizeof(wchar_t),
                       L"Software\\Classes\\SystemFileAssociations\\%s\\"
                       L"shellex\\ContextMenuHandlers\\%s",
                       VIDEO_EXTS[i], handlers[h]);
            delete_reg_tree(key_path);
        }
    }
    delete_reg_tree(L"Software\\Classes\\CLSID\\" CLSID_TEXT);
    return S_OK;
}

/* ---------------------------------------------------------- exports ---- */
STDAPI DllGetClassObject(REFCLSID clsid, REFIID riid, void **ppv) {
    if (!ppv) return E_POINTER;
    *ppv = NULL;
    if (!IsEqualCLSID(clsid, &CLSID_BuscadorLegendasMenu))
        return CLASS_E_CLASSNOTAVAILABLE;
    FactoryObj *factory = (FactoryObj *)calloc(1, sizeof(FactoryObj));
    if (!factory) return E_OUTOFMEMORY;
    factory->lpVtbl = &g_factory_vtbl;
    factory->ref = 1;
    InterlockedIncrement(&g_ref_count);
    HRESULT hr = Factory_QueryInterface((IClassFactory *)factory,
                                        riid, ppv);
    Factory_Release((IClassFactory *)factory);
    return hr;
}

STDAPI DllCanUnloadNow(void) {
    return (g_ref_count == 0 && g_lock_count == 0) ? S_OK : S_FALSE;
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        g_instance = instance;
        DisableThreadLibraryCalls(instance);
    }
    return TRUE;
}
