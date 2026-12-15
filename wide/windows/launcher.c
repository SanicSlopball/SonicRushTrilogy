// SonicRushWide.exe: starts the bundled Python with the trilogy launcher (launcher.py), which starts wideplay.py for the chosen game. Extra arguments are passed on.
#include <windows.h>
#include <stdio.h>
#include <wchar.h>
int wmain(int argc, wchar_t** argv) {
    wchar_t dir[MAX_PATH]; GetModuleFileNameW(NULL, dir, MAX_PATH); wchar_t* s = wcsrchr(dir, L'\\'); if (s) *s = 0;
    SetCurrentDirectoryW(dir);
    wchar_t cmd[32768]; swprintf(cmd, 32768, L"\"%ls\\python\\python.exe\" \"%ls\\wide\\launcher.py\"", dir, dir);
    for (int i = 1; i < argc; i++) { wcscat(cmd, L" \""); wcscat(cmd, argv[i]); wcscat(cmd, L"\""); }
    STARTUPINFOW si = { sizeof si }; PROCESS_INFORMATION pi; si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = GetStdHandle(STD_INPUT_HANDLE); si.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE); si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    if (!CreateProcessW(NULL, cmd, NULL, NULL, TRUE, 0, NULL, dir, &si, &pi)) { MessageBoxW(NULL, L"Could not start the bundled Python (python\\python.exe).", L"Sonic Rush widescreen", MB_ICONERROR); return 2; }
    WaitForSingleObject(pi.hProcess, INFINITE); DWORD rc = 0; GetExitCodeProcess(pi.hProcess, &rc);
    if (rc != 0) { wprintf(L"\nwideplay exited with code %lu. Press Enter to close.\n", rc); getchar(); }
    return (int)rc;
}
