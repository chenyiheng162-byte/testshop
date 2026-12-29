// Takes the place of tor\tor.exe in the throw-away copy of the program: runs torstand.py with the same
// arguments, working directory and standard streams, and takes it down when neroshopd ends this process.
#include <windows.h>
#include <string>

int wmain() {
    wchar_t self[32768];
    GetModuleFileNameW(nullptr, self, 32768);
    std::wstring script(self);
    script = script.substr(0, script.find_last_of(L'\\') + 1) + L"torstand.py";
    wchar_t python[32768];
    if (!GetEnvironmentVariableW(L"XOS_PYTHON", python, 32768)) return 2;
    std::wstring line = std::wstring(L"\"") + python + L"\" -u \"" + script + L"\"";
    const wchar_t *rest = GetCommandLineW();
    bool quoted = false;
    for (; *rest && (quoted || *rest != L' '); ++rest)
        if (*rest == L'"') quoted = !quoted;
    line += rest;
    HANDLE job = CreateJobObjectW(nullptr, nullptr);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limit = {};
    limit.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limit, sizeof(limit));
    STARTUPINFOW start = {};
    start.cb = sizeof(start);
    start.dwFlags = STARTF_USESTDHANDLES;
    start.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    start.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
    start.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    PROCESS_INFORMATION child = {};
    if (!CreateProcessW(nullptr, &line[0], nullptr, nullptr, TRUE, CREATE_NO_WINDOW | CREATE_SUSPENDED, nullptr, nullptr, &start, &child)) return 3;
    AssignProcessToJobObject(job, child.hProcess);
    ResumeThread(child.hThread);
    WaitForSingleObject(child.hProcess, INFINITE);
    return 0;
}
