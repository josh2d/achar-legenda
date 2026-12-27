/*
 * Achar Legenda - lancador do executavel unico.
 *
 * Este .exe carrega o aplicativo inteiro embutido como RECURSO
 * (RCDATA, dentro da secao .rsrc do PE - nada anexado depois do
 * fim do executavel, que era gatilho de antivirus). Na primeira
 * vez ele extrai tudo
 * para %LOCALAPPDATA%\BuscadorDeLegendas mostrando uma barrinha de
 * progresso, e depois abre o aplicativo sem janela de CMD.
 * Nas proximas vezes abre direto.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <commctrl.h>
#include <shlobj.h>
#include <shellapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#include "miniz.h"

#define APP_VERSION L"1.3.7"
/* Recurso com o ZIP do aplicativo (ver build/app.rc). */
#define PAYLOAD_RESOURCE_ID 101

static HWND g_window = NULL;
static HWND g_progress = NULL;
static HWND g_label = NULL;

static void show_error(const wchar_t *message) {
    MessageBoxW(NULL, message, L"Achar Legenda", MB_OK | MB_ICONERROR);
}

static void pump_messages(void) {
    MSG msg;
    while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
}

static LRESULT CALLBACK window_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_CLOSE) return 0; /* nao fechar no meio da extracao */
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static void create_progress_window(HINSTANCE instance) {
    INITCOMMONCONTROLSEX icc = {sizeof(icc), ICC_PROGRESS_CLASS};
    InitCommonControlsEx(&icc);

    WNDCLASSW wc = {0};
    wc.lpfnWndProc = window_proc;
    wc.hInstance = instance;
    wc.hCursor = LoadCursorW(NULL, IDC_ARROW);
    wc.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
    wc.lpszClassName = L"AcharLegendaLauncher";
    wc.hIcon = LoadIconW(instance, MAKEINTRESOURCEW(1));
    RegisterClassW(&wc);

    int width = 480, height = 170;
    int x = (GetSystemMetrics(SM_CXSCREEN) - width) / 2;
    int y = (GetSystemMetrics(SM_CYSCREEN) - height) / 2;
    g_window = CreateWindowExW(
        0, wc.lpszClassName, L"Achar Legenda",
        WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU,
        x, y, width, height, NULL, NULL, instance, NULL);
    if (!g_window) return;

    HFONT font = (HFONT)GetStockObject(DEFAULT_GUI_FONT);
    g_label = CreateWindowExW(
        0, L"STATIC",
        L"Preparando o Achar Legenda...\r\n"
        L"Isso acontece so uma vez e leva menos de um minuto.",
        WS_CHILD | WS_VISIBLE, 24, 22, width - 48, 44, g_window, NULL, instance, NULL);
    SendMessageW(g_label, WM_SETFONT, (WPARAM)font, TRUE);

    g_progress = CreateWindowExW(
        0, PROGRESS_CLASSW, NULL,
        WS_CHILD | WS_VISIBLE | PBS_SMOOTH,
        24, 82, width - 48, 24, g_window, NULL, instance, NULL);
    SendMessageW(g_progress, PBM_SETRANGE, 0, MAKELPARAM(0, 1000));

    ShowWindow(g_window, SW_SHOW);
    UpdateWindow(g_window);
    pump_messages();
}

static void set_progress(int done, int total) {
    if (g_progress && total > 0) {
        SendMessageW(g_progress, PBM_SETPOS, (WPARAM)(done * 1000 / total), 0);
    }
    pump_messages();
}

/* Cria todas as pastas do caminho (o ultimo componente pode ser arquivo
 * quando include_last e FALSE). */
static BOOL ensure_directories(wchar_t *path, BOOL include_last) {
    wchar_t buffer[MAX_PATH * 2];
    wcsncpy(buffer, path, sizeof(buffer) / sizeof(wchar_t) - 1);
    buffer[sizeof(buffer) / sizeof(wchar_t) - 1] = L'\0';
    size_t len = wcslen(buffer);
    if (!include_last) {
        wchar_t *slash = wcsrchr(buffer, L'\\');
        if (slash) *slash = L'\0';
        len = wcslen(buffer);
    }
    for (size_t i = 3; i <= len; i++) {
        if (buffer[i] == L'\\' || buffer[i] == L'\0') {
            wchar_t saved = buffer[i];
            buffer[i] = L'\0';
            if (!CreateDirectoryW(buffer, NULL)) {
                DWORD err = GetLastError();
                if (err != ERROR_ALREADY_EXISTS) return FALSE;
            }
            buffer[i] = saved;
        }
    }
    return TRUE;
}

static BOOL file_exists(const wchar_t *path) {
    DWORD attrs = GetFileAttributesW(path);
    return attrs != INVALID_FILE_ATTRIBUTES && !(attrs & FILE_ATTRIBUTE_DIRECTORY);
}

static BOOL marker_matches(const wchar_t *install_dir) {
    wchar_t marker[MAX_PATH * 2];
    _snwprintf(marker, sizeof(marker) / sizeof(wchar_t), L"%s\\.versao", install_dir);
    FILE *f = _wfopen(marker, L"r");
    if (!f) return FALSE;
    wchar_t content[64] = {0};
    fgetws(content, 64, f);
    fclose(f);
    content[wcscspn(content, L"\r\n")] = L'\0';
    return wcscmp(content, APP_VERSION) == 0;
}

static void write_marker(const wchar_t *install_dir) {
    wchar_t marker[MAX_PATH * 2];
    _snwprintf(marker, sizeof(marker) / sizeof(wchar_t), L"%s\\.versao", install_dir);
    FILE *f = _wfopen(marker, L"w");
    if (f) {
        fputws(APP_VERSION, f);
        fclose(f);
    }
}

/* Le o ZIP embutido como recurso RCDATA deste .exe. O ponteiro
   aponta para a memoria do proprio executavel (somente leitura);
   quem chama NAO libera. */
static const unsigned char *read_payload(size_t *out_size) {
    HRSRC resource = FindResourceW(NULL,
                                   MAKEINTRESOURCEW(PAYLOAD_RESOURCE_ID),
                                   RT_RCDATA);
    if (!resource) return NULL;
    HGLOBAL loaded = LoadResource(NULL, resource);
    if (!loaded) return NULL;
    DWORD size = SizeofResource(NULL, resource);
    const unsigned char *data =
        (const unsigned char *)LockResource(loaded);
    if (!data || size == 0) return NULL;
    *out_size = (size_t)size;
    return data;
}

static BOOL extract_payload(const wchar_t *install_dir) {
    size_t payload_size = 0;
    const unsigned char *payload = read_payload(&payload_size);
    if (!payload) {
        show_error(L"Nao consegui ler o conteudo embutido neste executavel.\r\n"
                   L"Baixe o arquivo de novo e tente outra vez.");
        return FALSE;
    }
    mz_zip_archive zip;
    memset(&zip, 0, sizeof(zip));
    if (!mz_zip_reader_init_mem(&zip, payload, payload_size, 0)) {
        show_error(L"O conteudo embutido neste executavel esta corrompido.\r\n"
                   L"Baixe o arquivo de novo e tente outra vez.");
        return FALSE;
    }

    BOOL ok = TRUE;
    mz_uint total = mz_zip_reader_get_num_files(&zip);
    for (mz_uint i = 0; i < total && ok; i++) {
        mz_zip_archive_file_stat stat;
        if (!mz_zip_reader_file_stat(&zip, i, &stat)) continue;
        if (mz_zip_reader_is_file_a_directory(&zip, i)) continue;
        if (strstr(stat.m_filename, "..")) continue;

        wchar_t relative[MAX_PATH * 2];
        MultiByteToWideChar(CP_UTF8, 0, stat.m_filename, -1,
                            relative, sizeof(relative) / sizeof(wchar_t));
        for (wchar_t *p = relative; *p; p++) {
            if (*p == L'/') *p = L'\\';
        }
        wchar_t dest[MAX_PATH * 2];
        _snwprintf(dest, sizeof(dest) / sizeof(wchar_t), L"%s\\%s", install_dir, relative);

        /* Preserva a configuracao e os downloads do usuario ao atualizar. */
        if (wcsstr(relative, L"app\\config.json") && file_exists(dest)) {
            set_progress((int)i + 1, (int)total);
            continue;
        }
        if (!ensure_directories(dest, FALSE)) { ok = FALSE; break; }

        size_t data_size = 0;
        void *data = mz_zip_reader_extract_to_heap(&zip, i, &data_size, 0);
        if (!data && data_size > 0) { ok = FALSE; break; }
        HANDLE out = CreateFileW(dest, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                                 FILE_ATTRIBUTE_NORMAL, NULL);
        if (out == INVALID_HANDLE_VALUE && file_exists(dest)) {
            /* Arquivo em uso (app aberto/atualizando por cima): o
               Windows nao deixa sobrescrever, mas deixa renomear.
               Afasta o antigo e escreve o novo no lugar. */
            wchar_t aside[MAX_PATH * 2];
            _snwprintf(aside, sizeof(aside) / sizeof(wchar_t),
                       L"%s.antigo-%lu", dest, (unsigned long)GetTickCount());
            if (MoveFileExW(dest, aside, MOVEFILE_REPLACE_EXISTING)) {
                out = CreateFileW(dest, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                                  FILE_ATTRIBUTE_NORMAL, NULL);
            }
        }
        if (out == INVALID_HANDLE_VALUE) {
            mz_free(data);
            ok = FALSE;
            break;
        }
        size_t remaining = data_size;
        unsigned char *cursor = (unsigned char *)data;
        while (remaining > 0) {
            DWORD chunk = remaining > (16u << 20) ? (16u << 20) : (DWORD)remaining;
            DWORD written = 0;
            if (!WriteFile(out, cursor, chunk, &written, NULL) || written == 0) {
                ok = FALSE;
                break;
            }
            cursor += written;
            remaining -= written;
        }
        CloseHandle(out);
        mz_free(data);
        if (i % 25 == 0 || i + 1 == total) set_progress((int)i + 1, (int)total);
    }
    mz_zip_reader_end(&zip);
    if (!ok) {
        show_error(L"Nao consegui preparar os arquivos do aplicativo.\r\n"
                   L"Confira se ha espaco livre no disco e tente de novo.");
    }
    return ok;
}

/* Acrescenta um argumento entre aspas, escapando aspas e barras
   finais conforme as regras do Windows. */
static void append_quoted_arg(wchar_t *command, size_t capacity,
                              const wchar_t *arg) {
    size_t len = wcslen(command);
    if (len + 4 >= capacity) return;
    command[len++] = L' ';
    command[len++] = L'"';
    int backslashes = 0;
    for (const wchar_t *p = arg; *p; p++) {
        if (*p == L'\\') {
            backslashes++;
            continue;
        }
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

int WINAPI WinMain(HINSTANCE instance, HINSTANCE prev, LPSTR cmd_line, int show) {
    (void)prev; (void)show;

    HANDLE mutex = CreateMutexW(NULL, TRUE, L"Local\\AcharLegendaLauncher");
    if (mutex && GetLastError() == ERROR_ALREADY_EXISTS) {
        MessageBoxW(NULL, L"O Achar Legenda ja esta abrindo, aguarde um instante.",
                    L"Achar Legenda", MB_OK | MB_ICONINFORMATION);
        return 0;
    }

    wchar_t local_app_data[MAX_PATH];
    wchar_t install_dir[MAX_PATH * 2];
    if (SUCCEEDED(SHGetFolderPathW(NULL, CSIDL_LOCAL_APPDATA, NULL, 0, local_app_data))) {
        _snwprintf(install_dir, sizeof(install_dir) / sizeof(wchar_t),
                   L"%s\\BuscadorDeLegendas", local_app_data);
    } else {
        wchar_t exe_path[MAX_PATH * 2];
        GetModuleFileNameW(NULL, exe_path, sizeof(exe_path) / sizeof(wchar_t));
        wchar_t *slash = wcsrchr(exe_path, L'\\');
        if (slash) *slash = L'\0';
        _snwprintf(install_dir, sizeof(install_dir) / sizeof(wchar_t),
                   L"%s\\BuscadorDeLegendas", exe_path);
    }

    /* Processo do app: pythonw.exe ORIGINAL do Python embutido,
       sem remendo. A copia renomeada das versoes antigas
       (python\\AcharLegenda.exe) virou gatilho de antivirus
       (Defender bloqueou o download da v1.2.8) e saiu na v1.3.0;
       no Gerenciador de Tarefas aparece "Python". */
    wchar_t pythonw[MAX_PATH * 2];
    wchar_t app_py[MAX_PATH * 2], app_dir[MAX_PATH * 2];
    _snwprintf(pythonw, sizeof(pythonw) / sizeof(wchar_t),
               L"%s\\python\\pythonw.exe", install_dir);
    _snwprintf(app_py, sizeof(app_py) / sizeof(wchar_t),
               L"%s\\app\\app.py", install_dir);
    _snwprintf(app_dir, sizeof(app_dir) / sizeof(wchar_t), L"%s\\app", install_dir);

    if (!marker_matches(install_dir) || !file_exists(pythonw) ||
        !file_exists(app_py)) {
        create_progress_window(instance);
        ensure_directories(install_dir, TRUE);
        BOOL ok = extract_payload(install_dir);
        if (g_window) DestroyWindow(g_window);
        if (!ok) return 1;
        write_marker(install_dir);
        /* Tira executaveis que versoes antigas deixavam na pasta
           (interpretador remendado, python.exe de console, venv):
           instalacao mais comum para o antivirus. Se algum estiver
           em uso, o app apaga na instalacao do menu. */
        const wchar_t *legacy[] = {
            L"python\\AcharLegenda.exe",
            L"python\\python.exe",
            L"python\\Lib\\venv\\scripts\\nt\\python.exe",
            L"python\\Lib\\venv\\scripts\\nt\\pythonw.exe",
        };
        for (size_t i = 0; i < sizeof(legacy) / sizeof(legacy[0]); i++) {
            wchar_t path[MAX_PATH * 2];
            _snwprintf(path, sizeof(path) / sizeof(wchar_t), L"%s\\%s",
                       install_dir, legacy[i]);
            DeleteFileW(path);
        }
    }

    /* Repassa os argumentos (ex.: caminho do video com espacos e
       acentos) usando a linha de comando Unicode e quoting correto. */
    (void)cmd_line;

    /* Abre o app pelo pythonw.exe original. Uma segunda tentativa
       apos pausa curta cobre o antivirus escaneando o arquivo
       recem-extraido. */
    DWORD errors[2] = {0, 0};
    PROCESS_INFORMATION process = {0};
    BOOL started = FALSE;
    for (int attempt = 0; attempt < 2 && !started; attempt++) {
        if (!file_exists(pythonw)) {
            errors[attempt] = ERROR_FILE_NOT_FOUND;
            continue;
        }
        wchar_t command[MAX_PATH * 8];
        _snwprintf(command, sizeof(command) / sizeof(wchar_t),
                   L"\"%s\" \"%s\"", pythonw, app_py);
        int argc = 0;
        LPWSTR *argv = CommandLineToArgvW(GetCommandLineW(), &argc);
        if (argv) {
            for (int i = 1; i < argc; i++) {
                append_quoted_arg(command, sizeof(command) / sizeof(wchar_t),
                                  argv[i]);
            }
            LocalFree(argv);
        }
        STARTUPINFOW startup = {sizeof(startup)};
        memset(&process, 0, sizeof(process));
        started = CreateProcessW(NULL, command, NULL, NULL, FALSE,
                                 0, NULL, app_dir,
                                 &startup, &process);
        if (!started) {
            errors[attempt] = GetLastError();
            if (attempt == 0) Sleep(1000); /* antivirus escaneando */
        }
    }
    if (!started) {
        wchar_t message[512];
        _snwprintf(message, sizeof(message) / sizeof(wchar_t),
                   L"Nao consegui abrir o aplicativo.\r\n"
                   L"O Windows bloqueou a abertura (codigos %lu e %lu).\r\n"
                   L"Confira se o antivirus nao bloqueou o Achar Legenda "
                   L"e tente abrir o executavel de novo.",
                   (unsigned long)errors[0], (unsigned long)errors[1]);
        show_error(message);
        return 1;
    }
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    if (mutex) CloseHandle(mutex);
    return 0;
}
