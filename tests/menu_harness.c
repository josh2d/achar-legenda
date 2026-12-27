/*
 * Harness de teste da DLL do submenu (Wine).
 * Carrega a extensao de verdade via CoCreateInstance (registro HKCU),
 * inicializa com um video de amostra, monta o menu, simula a abertura
 * da caixinha (WM_INITMENUPOPUP), lista os itens e, se pedido, invoca
 * uma legenda e espera o .srt aparecer ao lado do video.
 *
 * Uso: menu_harness.exe "<video>" [indice-invocar|-1] [srt-esperado]
 * Indice >= 100 invoca a faixa embutida (indice-100) da caixinha
 * "Extrair legenda embutida" (so .mkv, logo abaixo do item 0).
 */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <shlobj.h>
#include <shellapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

static const CLSID CLSID_Menu = {
    0x7B3F2A91, 0x4C6D, 0x4E8A,
    {0x9F, 0x21, 0x5A, 0x8C, 0x3D, 0x6E, 0x1B, 0x47}};

/* IDataObject minimo: devolve CF_HDROP com um arquivo. */
typedef struct DataObj {
    IDataObjectVtbl *lpVtbl;
    LONG ref;
    wchar_t file[MAX_PATH * 2];
} DataObj;

static HRESULT WINAPI Data_QueryInterface(IDataObject *self, REFIID riid,
                                          void **ppv) {
    if (!ppv) return E_POINTER;
    *ppv = NULL;
    if (IsEqualIID(riid, &IID_IUnknown) ||
        IsEqualIID(riid, &IID_IDataObject)) {
        *ppv = self;
        IDataObject_AddRef(self);
        return S_OK;
    }
    return E_NOINTERFACE;
}
static ULONG WINAPI Data_AddRef(IDataObject *self) {
    return (ULONG)InterlockedIncrement(&((DataObj *)self)->ref);
}
static ULONG WINAPI Data_Release(IDataObject *self) {
    DataObj *obj = (DataObj *)self;
    LONG ref = InterlockedDecrement(&obj->ref);
    if (ref == 0) free(obj);
    return (ULONG)ref;
}
static HRESULT WINAPI Data_GetData(IDataObject *self, FORMATETC *format,
                                   STGMEDIUM *medium) {
    DataObj *obj = (DataObj *)self;
    if (!format || !medium || format->cfFormat != CF_HDROP ||
        !(format->tymed & TYMED_HGLOBAL))
        return DV_E_FORMATETC;
    size_t path_bytes = (wcslen(obj->file) + 2) * sizeof(wchar_t);
    HGLOBAL mem = GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT,
                              sizeof(DROPFILES) + path_bytes);
    if (!mem) return E_OUTOFMEMORY;
    DROPFILES *drop = (DROPFILES *)GlobalLock(mem);
    drop->pFiles = sizeof(DROPFILES);
    drop->fWide = TRUE;
    memcpy((char *)drop + sizeof(DROPFILES), obj->file, path_bytes);
    GlobalUnlock(mem);
    medium->tymed = TYMED_HGLOBAL;
    medium->hGlobal = mem;
    medium->pUnkForRelease = NULL;
    return S_OK;
}
static HRESULT WINAPI Data_GetDataHere(IDataObject *s, FORMATETC *f,
                                       STGMEDIUM *m) {
    (void)s; (void)f; (void)m; return E_NOTIMPL;
}
static HRESULT WINAPI Data_QueryGetData(IDataObject *s, FORMATETC *f) {
    (void)s;
    return (f && f->cfFormat == CF_HDROP) ? S_OK : DV_E_FORMATETC;
}
static HRESULT WINAPI Data_GetCanonical(IDataObject *s, FORMATETC *in,
                                        FORMATETC *out) {
    (void)s; (void)in; (void)out; return E_NOTIMPL;
}
static HRESULT WINAPI Data_SetData(IDataObject *s, FORMATETC *f,
                                   STGMEDIUM *m, BOOL release) {
    (void)s; (void)f; (void)m; (void)release; return E_NOTIMPL;
}
static HRESULT WINAPI Data_EnumFormat(IDataObject *s, DWORD dir,
                                      IEnumFORMATETC **out) {
    (void)s; (void)dir; (void)out; return E_NOTIMPL;
}
static HRESULT WINAPI Data_DAdvise(IDataObject *s, FORMATETC *f, DWORD adv,
                                   IAdviseSink *sink, DWORD *conn) {
    (void)s; (void)f; (void)adv; (void)sink; (void)conn; return E_NOTIMPL;
}
static HRESULT WINAPI Data_DUnadvise(IDataObject *s, DWORD conn) {
    (void)s; (void)conn; return E_NOTIMPL;
}
static HRESULT WINAPI Data_EnumDAdvise(IDataObject *s,
                                       IEnumSTATDATA **out) {
    (void)s; (void)out; return E_NOTIMPL;
}
static IDataObjectVtbl g_data_vtbl = {
    Data_QueryInterface, Data_AddRef, Data_Release, Data_GetData,
    Data_GetDataHere, Data_QueryGetData, Data_GetCanonical, Data_SetData,
    Data_EnumFormat, Data_DAdvise, Data_DUnadvise, Data_EnumDAdvise,
};

static void print_menu(HMENU menu, const char *title) {
    int count = GetMenuItemCount(menu);
    printf("%s: %d item(ns)\n", title, count);
    for (int i = 0; i < count; i++) {
        wchar_t text[512] = {0};
        MENUITEMINFOW info;
        memset(&info, 0, sizeof(info));
        info.cbSize = sizeof(info);
        info.fMask = MIIM_STRING | MIIM_ID | MIIM_SUBMENU | MIIM_STATE | MIIM_BITMAP;
        info.dwTypeData = text;
        info.cch = sizeof(text) / sizeof(wchar_t);
        if (GetMenuItemInfoW(menu, i, TRUE, &info)) {
            char utf8[1024] = {0};
            WideCharToMultiByte(CP_UTF8, 0, text, -1, utf8,
                                sizeof(utf8), NULL, NULL);
            printf("  [%d] id=%u%s%s%s \"%s\"\n", i, info.wID,
                   info.hSubMenu ? " submenu" : "",
                   info.hbmpItem ? " com-logo" : "",
                   (info.fState & MFS_GRAYED) ? " (desabilitado)" : "",
                   utf8);
        }
    }
    fflush(stdout);
}

int wmain(int argc, wchar_t **argv) {
    if (argc < 2) {
        printf("uso: menu_harness.exe \"<video>\" [invocar|-1] [srt]\n");
        return 2;
    }
    const wchar_t *video = argv[1];
    int invoke_index = argc > 2 ? _wtoi(argv[2]) : -1;
    const wchar_t *expected_srt = argc > 3 ? argv[3] : NULL;
    SetConsoleOutputCP(CP_UTF8);

    HRESULT hr = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    if (FAILED(hr)) { printf("CoInitialize falhou: 0x%08lx\n", hr); return 1; }

    IContextMenu3 *menu_obj = NULL;
    hr = CoCreateInstance(&CLSID_Menu, NULL, CLSCTX_INPROC_SERVER,
                          &IID_IContextMenu3, (void **)&menu_obj);
    printf("CoCreateInstance(IContextMenu3): 0x%08lx\n", hr);
    if (FAILED(hr) || !menu_obj) return 1;

    IShellExtInit *init = NULL;
    hr = IContextMenu3_QueryInterface(menu_obj, &IID_IShellExtInit,
                                      (void **)&init);
    printf("QueryInterface(IShellExtInit): 0x%08lx\n", hr);
    if (FAILED(hr)) return 1;

    DataObj *data = (DataObj *)calloc(1, sizeof(DataObj));
    data->lpVtbl = &g_data_vtbl;
    data->ref = 1;
    wcsncpy(data->file, video, MAX_PATH * 2 - 1);
    hr = IShellExtInit_Initialize(init, NULL, (IDataObject *)data, NULL);
    printf("Initialize(\"%ls\"): 0x%08lx\n", video, hr);
    if (FAILED(hr)) return 1;

    HMENU menu = CreatePopupMenu();
    ULONGLONG started = GetTickCount64();
    hr = IContextMenu3_QueryContextMenu(menu_obj, menu, 0, 1000, 1099, CMF_NORMAL);
    printf("QueryContextMenu: 0x%08lx (codigo=%ld)\n", hr,
           (long)HRESULT_CODE(hr));
    print_menu(menu, "menu principal");

    MENUITEMINFOW top;
    wchar_t top_text[256] = {0};
    memset(&top, 0, sizeof(top));
    top.cbSize = sizeof(top);
    top.fMask = MIIM_SUBMENU | MIIM_STRING | MIIM_BITMAP;
    top.dwTypeData = top_text;
    top.cch = sizeof(top_text) / sizeof(wchar_t);
    if (!GetMenuItemInfoW(menu, 0, TRUE, &top) || !top.hSubMenu) {
        printf("ERRO: item sem submenu\n");
        return 1;
    }
    if (wcscmp(top_text, L"Achar legenda") != 0) {
        printf("ERRO: texto do item nao e 'Achar legenda'\n");
        return 1;
    }
    if (!top.hbmpItem) {
        printf("ERRO: item sem logo (hbmpItem nulo)\n");
        return 1;
    }
    {
        BITMAP bmp;
        memset(&bmp, 0, sizeof(bmp));
        if (!GetObjectW(top.hbmpItem, sizeof(bmp), &bmp)) {
            printf("ERRO: GetObject do bitmap falhou\n");
            return 1;
        }
        int w = bmp.bmWidth, h = bmp.bmHeight;
        unsigned char *pixels = (unsigned char *)calloc(
            (size_t)w * h, 4);
        BITMAPINFO info;
        memset(&info, 0, sizeof(info));
        info.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
        info.bmiHeader.biWidth = w;
        info.bmiHeader.biHeight = -h;
        info.bmiHeader.biPlanes = 1;
        info.bmiHeader.biBitCount = 32;
        info.bmiHeader.biCompression = BI_RGB;
        HDC dc = GetDC(NULL);
        int lines = GetDIBits(dc, top.hbmpItem, 0, h, pixels, &info,
                              DIB_RGB_COLORS);
        if (dc) ReleaseDC(NULL, dc);
        int colored = 0, opaque = 0;
        for (int i = 0; i < w * h; i++) {
            unsigned char *px = pixels + i * 4; /* BGRA */
            if (px[3] > 10) opaque++;
            if (px[3] > 10 && (px[0] > 40 || px[1] > 40 || px[2] > 40) &&
                !(px[0] > 240 && px[1] > 240 && px[2] > 240))
                colored++;
        }
        printf("logo do item: bitmap %dx%d, linhas=%d, pixels opacos=%d, "
               "coloridos=%d\n", w, h, lines, opaque, colored);
        free(pixels);
        if (lines != h || opaque < 20 || colored < 10) {
            printf("ERRO: logo do item vazia/sem cor\n");
            return 1;
        }
    }
    print_menu(top.hSubMenu, "caixinha (antes de abrir)");

    LRESULT result = 0;
    hr = IContextMenu3_HandleMenuMsg2(
        menu_obj, WM_INITMENUPOPUP, (WPARAM)top.hSubMenu,
        MAKELPARAM(0, FALSE), &result);
    ULONGLONG elapsed = GetTickCount64() - started;
    printf("HandleMenuMsg2(WM_INITMENUPOPUP): 0x%08lx em %llu ms\n",
           hr, (unsigned long long)elapsed);
    print_menu(top.hSubMenu, "caixinha (depois de abrir)");

    /* Segundo item: num .mkv tem que ser "Extrair legenda
       embutida" logo abaixo, tambem com setinha; noutro formato,
       nao pode existir. */
    const wchar_t *dot = wcsrchr(video, L'.');
    BOOL is_mkv = dot && _wcsicmp(dot, L".mkv") == 0;
    int top_count = GetMenuItemCount(menu);
    printf("itens no menu principal: %d (mkv=%d)\n", top_count,
           (int)is_mkv);
    HMENU extract_submenu = NULL;
    if (is_mkv) {
        MENUITEMINFOW second;
        wchar_t second_text[256] = {0};
        memset(&second, 0, sizeof(second));
        second.cbSize = sizeof(second);
        second.fMask = MIIM_SUBMENU | MIIM_STRING | MIIM_BITMAP;
        second.dwTypeData = second_text;
        second.cch = sizeof(second_text) / sizeof(wchar_t);
        if (top_count != 2 ||
            !GetMenuItemInfoW(menu, 1, TRUE, &second) ||
            !second.hSubMenu ||
            wcscmp(second_text, L"Extrair legenda embutida") != 0) {
            printf("ERRO: 'Extrair legenda embutida' nao esta logo "
                   "abaixo do 'Achar legenda' com setinha\n");
            return 1;
        }
        if (!second.hbmpItem) {
            printf("ERRO: item extrair sem logo\n");
            return 1;
        }
        printf("ok: 'Achar legenda' e logo abaixo 'Extrair legenda "
               "embutida', os dois com setinha e logo\n");
        extract_submenu = second.hSubMenu;
        print_menu(extract_submenu, "caixinha faixas (antes de abrir)");
        ULONGLONG track_started = GetTickCount64();
        hr = IContextMenu3_HandleMenuMsg2(
            menu_obj, WM_INITMENUPOPUP, (WPARAM)extract_submenu,
            MAKELPARAM(1, FALSE), &result);
        printf("HandleMenuMsg2(faixas): 0x%08lx em %llu ms\n", hr,
               (unsigned long long)(GetTickCount64() - track_started));
        print_menu(extract_submenu, "caixinha faixas (depois de abrir)");
    } else if (top_count != 1) {
        printf("ERRO: item extrair apareceu fora do .mkv\n");
        return 1;
    } else {
        printf("ok: sem item extrair fora do .mkv\n");
    }

    int rc = 0;
    if (invoke_index >= 0) {
        UINT offset = invoke_index >= 100
            ? 14 + (UINT)(invoke_index - 100) /* CMD_TRACK_FIRST */
            : 1 + (UINT)invoke_index;        /* CMD_SUB_FIRST */
        CMINVOKECOMMANDINFOEX info;
        memset(&info, 0, sizeof(info));
        info.cbSize = sizeof(info);
        info.fMask = CMIC_MASK_UNICODE;
        info.lpVerb = MAKEINTRESOURCEA(offset);
        info.lpVerbW = MAKEINTRESOURCEW(offset);
        info.nShow = SW_SHOWNORMAL;
        hr = IContextMenu3_InvokeCommand(
            menu_obj, (LPCMINVOKECOMMANDINFO)&info);
        printf("InvokeCommand(offset=%u): 0x%08lx\n", offset, hr);
        if (FAILED(hr)) rc = 1;
        if (expected_srt && rc == 0) {
            BOOL found = FALSE;
            for (int i = 0; i < 120; i++) {
                if (GetFileAttributesW(expected_srt) !=
                    INVALID_FILE_ATTRIBUTES) { found = TRUE; break; }
                Sleep(500);
            }
            if (found) {
                WIN32_FILE_ATTRIBUTE_DATA attr;
                GetFileAttributesExW(expected_srt, GetFileExInfoStandard,
                                     &attr);
                printf("SRT pronto: \"%ls\" (%lu bytes)\n", expected_srt,
                       (unsigned long)attr.nFileSizeLow);
            } else {
                printf("ERRO: SRT nao apareceu: \"%ls\"\n", expected_srt);
                rc = 1;
            }
        }
    }
    DestroyMenu(menu);
    IDataObject_Release((IDataObject *)data);
    IShellExtInit_Release(init);
    IContextMenu3_Release(menu_obj);
    CoUninitialize();
    printf("harness %s\n", rc == 0 ? "OK" : "FALHOU");
    return rc;
}
