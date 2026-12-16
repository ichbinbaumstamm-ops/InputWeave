Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "WinVer.nsh"
!include "x64.nsh"
!include "WordFunc.nsh"

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\InputWeave"
!define APP_MUTEX "Local\InputWeave.SingleInstance"
!define SETUP_MUTEX "Local\InputWeave.Setup"

Name "InputWeave"
OutFile "${SETUP_OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\InputWeave"
RequestExecutionLevel user
SetCompress auto
SetCompressor /SOLID lzma
VIProductVersion "${APP_VERSION}.0"
VIAddVersionKey "ProductName" "InputWeave"
VIAddVersionKey "FileDescription" "InputWeave Setup"
VIAddVersionKey "FileVersion" "${APP_VERSION}"
VIAddVersionKey "LegalCopyright" "InputWeave contributors"

!define MUI_ICON "${APP_ICON}"
!define MUI_FINISHPAGE_RUN "$INSTDIR\InputWeave.exe"
!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "German"
!insertmacro MUI_LANGUAGE "Arabic"

LangString Unsupported ${LANG_ENGLISH} "InputWeave requires Windows 10 or later on an Intel or AMD 64-bit PC."
LangString Unsupported ${LANG_GERMAN} "InputWeave benötigt Windows 10 oder neuer auf einem 64-Bit-PC mit Intel- oder AMD-Prozessor."
LangString Unsupported ${LANG_ARABIC} "يتطلب InputWeave نظام Windows 10 أو أحدث على جهاز Intel أو AMD ‏64 بت."
LangString CloseApp ${LANG_ENGLISH} "Close InputWeave and run the setup again."
LangString CloseApp ${LANG_GERMAN} "Schließe InputWeave und starte das Setup erneut."
LangString CloseApp ${LANG_ARABIC} "أغلق InputWeave ثم شغّل برنامج الإعداد مرة أخرى."
LangString NewerInstalled ${LANG_ENGLISH} "A newer version of InputWeave is already installed."
LangString NewerInstalled ${LANG_GERMAN} "Eine neuere Version von InputWeave ist bereits installiert."
LangString NewerInstalled ${LANG_ARABIC} "إصدار أحدث من InputWeave مثبت بالفعل."
LangString SetupFailed ${LANG_ENGLISH} "InputWeave setup failed. Check the installation folder and try again."
LangString SetupFailed ${LANG_GERMAN} "InputWeave konnte nicht eingerichtet werden. Prüfe den Installationsordner und versuche es erneut."
LangString SetupFailed ${LANG_ARABIC} "تعذر إعداد InputWeave. تحقق من مجلد التثبيت وحاول مرة أخرى."

!macro AcquireSetupMutex
  ; Keep the handle open until the setup process exits.
  System::Call 'kernel32::CreateMutexW(p 0, i 0, w "${SETUP_MUTEX}") p.r0 ?e'
  Pop $1
  ${If} $0 == 0
  ${OrIf} $1 == 183
    Abort
  ${EndIf}
!macroend

Function .onInit
  !insertmacro AcquireSetupMutex
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\InputWeave"
  ${IfNot} ${AtLeastWin10}
  ${OrIfNot} ${IsNativeAMD64}
    MessageBox MB_ICONSTOP "$(Unsupported)" /SD IDOK
    Abort
  ${EndIf}
  ReadRegStr $0 HKCU "${UNINSTALL_KEY}" "DisplayVersion"
  ${VersionCompare} "$0" "${APP_VERSION}" $1
  ${If} $1 == 1
    MessageBox MB_ICONSTOP "$(NewerInstalled)" /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Function un.onInit
  !insertmacro AcquireSetupMutex
FunctionEnd

!macro WaitForInputWeave
  StrCpy $2 0
  ${Do}
    System::Call 'kernel32::OpenMutexW(i 0x00100000, i 0, w "${APP_MUTEX}") p.r0'
    ${If} $0 == 0
      ${ExitDo}
    ${EndIf}
    System::Call 'kernel32::CloseHandle(p r0)'
    ${If} $2 >= 20
      MessageBox MB_ICONSTOP "$(CloseApp)" /SD IDOK
      Abort
    ${EndIf}
    Sleep 250
    IntOp $2 $2 + 1
  ${Loop}
!macroend

Section
  !insertmacro WaitForInputWeave
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  ClearErrors
  File "/oname=InputWeave.new" "${APP_BINARY}"
  IfErrors failed
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  IfErrors failed
  ; A one-file bootloader can still hold the old binary briefly after the
  ; named mutex is gone. Retry the atomic replacement on the same volume.
  StrCpy $2 0
  ${Do}
    System::Call 'kernel32::MoveFileExW(w "$INSTDIR\InputWeave.new", w "$INSTDIR\InputWeave.exe", i 9) i.r0'
    ${If} $0 != 0
      ${ExitDo}
    ${EndIf}
    ${If} $2 >= 20
      Goto failed
    ${EndIf}
    Sleep 250
    IntOp $2 $2 + 1
  ${Loop}
  CreateShortcut "$SMPROGRAMS\InputWeave.lnk" "$INSTDIR\InputWeave.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "InputWeave"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\InputWeave.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
  Goto done

  failed:
    Delete "$INSTDIR\InputWeave.new"
    MessageBox MB_ICONSTOP "$(SetupFailed)" /SD IDOK
    Abort
  done:
SectionEnd

Section "Uninstall"
  !insertmacro WaitForInputWeave
  SetShellVarContext current
  ClearErrors
  Delete "$INSTDIR\InputWeave.exe"
  IfErrors uninstall_failed
  Delete "$INSTDIR\Uninstall.exe"
  Delete "$SMPROGRAMS\InputWeave.lnk"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  RMDir "$INSTDIR"
  Goto uninstall_done
  uninstall_failed:
    MessageBox MB_ICONSTOP "$(CloseApp)" /SD IDOK
    Abort
  uninstall_done:
SectionEnd
