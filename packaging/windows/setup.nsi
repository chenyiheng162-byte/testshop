Unicode true
RequestExecutionLevel user
Name "neroshop"
OutFile "neroshop-windows-x86_64-setup.exe"
InstallDir "$LOCALAPPDATA\Programs\neroshop"
SetCompressor /SOLID lzma
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\neroshop"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK "neroshop requires 64-bit Windows."
    Abort
  ${EndIf}
FunctionEnd

; neroshopd and tor keep running after the client is closed and lock their files.
; Stop the programs that run from the install folder, and only those. A 32-bit
; installer needs Sysnative: 32-bit PowerShell cannot read the path of a 64-bit process.
!macro StopPrograms
  System::Call 'kernel32::SetEnvironmentVariable(t "NEROSHOP_DIR", t "$INSTDIR")'
  StrCpy $1 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  IfFileExists "$1" +2
  StrCpy $1 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
  nsExec::Exec `"$1" -NoProfile -NonInteractive -Command "$$p = Get-Process neroshop, neroshopd, tor -ErrorAction SilentlyContinue | Where-Object { $$_.Path -and $$_.Path.StartsWith($$env:NEROSHOP_DIR + '\', 'OrdinalIgnoreCase') }; if ($$p) { $$p | Stop-Process -Force; $$p | Wait-Process -Timeout 15 }"`
  Pop $0
  DetailPrint "Stopping neroshop programs: $0"
!macroend

Section "neroshop"
  !insertmacro StopPrograms
  SetShellVarContext current
  SetRegView 64
  SetOutPath "$INSTDIR"
  File /r "app\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ; TorManager falls back to tor/tor.exe under the working directory.
  SetOutPath "$INSTDIR"
  CreateShortcut "$SMPROGRAMS\neroshop.lnk" "$INSTDIR\neroshop.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "neroshop"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\neroshop.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
SectionEnd

Section "Uninstall"
  !insertmacro StopPrograms
  SetShellVarContext current
  SetRegView 64
  SetOutPath "$TEMP"
  Delete "$SMPROGRAMS\neroshop.lnk"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  !include "remove.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
