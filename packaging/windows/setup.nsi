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

Section "neroshop"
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
  SetShellVarContext current
  SetRegView 64
  SetOutPath "$TEMP"
  Delete "$SMPROGRAMS\neroshop.lnk"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  !include "remove.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
