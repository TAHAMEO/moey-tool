; CLIPFORGE for Windows — setup.exe
;
; Setup looks at the PC first and installs what suits it:
;   Windows 10 (1607 or later) and 11, 64-bit Intel/AMD: the whole app.
;   Windows 7, 8, 8.1, 32-bit or ARM PCs, older Windows 10: the video engine (Python 3.12, PostgreSQL, FFmpeg, the AI
;   models) can't start there, so setup adds a "CLIPFORGE" shortcut that opens the CLIPFORGE of another PC in the same
;   home network (Settings > Other PCs and apps on that PC; clipforge/share.py). Nothing else is installed.
;   setup.exe /connect=192.168.1.20 (the address without "http://": NSIS ends an option at a slash) does the same on any PC, without questions with /S.
;
; Build (on Linux or Windows, NSIS 3):   installer/windows/build.sh
; CLIPFORGE runs as an ordinary Windows app: no Docker, no Linux, no WSL, and setup needs no
; administrator rights. It installs into %LOCALAPPDATA%\ClipForge (or the folder you choose). All
; the work is done by scripts\install.ps1, one step at a time, so the progress bar moves and the
; details list shows what is happening. Running setup again updates CLIPFORGE and keeps all data.

Unicode true
SetCompressor /SOLID lzma
ManifestDPIAware true

!ifndef VERSION
  !define VERSION "0.11.0"
!endif
!ifndef PAYLOAD
  !define PAYLOAD "build\payload"
!endif
!ifndef OUTFILE
  !define OUTFILE "build\ClipForge-Setup-${VERSION}.exe"
!endif

!define APP "CLIPFORGE"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipForge"
; setup.exe is a 32-bit program: Windows shows it SysWOW64 (32-bit programs only) when it asks for
; System32. "Sysnative" is how a 32-bit program reaches the real, 64-bit System32.
!define SYSNATIVE "$WINDIR\Sysnative"
!define PS '"${SYSNATIVE}\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File'
!define LAUNCHER '"$INSTDIR\app\installer\windows\scripts\clipforge.ps1"'

Name "${APP}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\ClipForge"
InstallDirRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipForge" "InstallLocation"  ; updates go to the same folder
RequestExecutionLevel user   ; everything is installed for you alone, in your own folders
ShowInstDetails show
ShowUninstDetails show
BrandingText "${APP} ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileDescription" "${APP} setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "CLIPFORGE"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "nsDialogs.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!include "WordFunc.nsh"
!insertmacro WordReplace

!define MUI_ICON "clipforge.ico"
!define MUI_UNICON "clipforge.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Install ${APP}"
!define MUI_WELCOMEPAGE_TEXT "${APP} turns your long videos into Shorts and Reels and publishes them.$\r$\n$\r$\n${APP} runs as an ordinary Windows app — no Docker, no Linux, no administrator rights. Setup downloads what it needs (Python, its database and video tools: about 1.2 GB, plus the 1.6 GB speech model) and takes about 10–20 minutes, depending on your connection.$\r$\n$\r$\nKeep the PC on and connected while setup runs."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Open ${APP} now"
!define MUI_FINISHPAGE_RUN_FUNCTION OpenClipForge

Var Companion          ; 1: this PC opens another PC's CLIPFORGE
Var CompanionWhy
Var CompanionAddress
Var AddressBox
Var WindowsName
Var WantDesktop
Var WantAutostart
Var DesktopBox
Var AutostartBox
Var Failed

!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipWhenCompanion
!insertmacro MUI_PAGE_WELCOME
Page custom CompanionPage CompanionLeave
Page custom OptionsPage OptionsLeave
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipWhenCompanion
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipFinishOnFailure
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  StrCpy $Companion "0"
  StrCpy $CompanionAddress ""
  Call DetectWindows
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/connect=" $1
  ${IfNot} ${Errors}
    StrCpy $CompanionAddress $1
    ${If} $Companion == "0"
      StrCpy $Companion "1"
      StrCpy $CompanionWhy "This PC will use the ${APP} of another PC."
    ${EndIf}
  ${EndIf}
  ${If} $Companion == "1"
    ${IfNot} ${FileExists} "$INSTDIR\app\*.*"
      Return
    ${EndIf}
    ; the whole app is already here: never put the small version over it
    MessageBox MB_ICONSTOP "${APP} is already installed in $INSTDIR on this PC. Uninstall it first if you want this PC to use another PC's ${APP}." /SD IDOK
    Abort
  ${EndIf}
  ; Older versions continued after a restart with "setup.exe /resume". Nothing needs a restart any
  ; more: such a leftover start just ends.
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/resume" $1
  ${IfNot} ${Errors}
    Quit
  ${EndIf}
  ReadRegDWORD $WantDesktop HKCU "${UNINSTALL_KEY}" "DesktopShortcut"
  ReadRegDWORD $WantAutostart HKCU "${UNINSTALL_KEY}" "Autostart"
  ${If} $WantDesktop == ""
    StrCpy $WantDesktop ${BST_CHECKED}
  ${EndIf}
  ${If} $WantAutostart == ""
    StrCpy $WantAutostart ${BST_UNCHECKED}
  ${EndIf}
  StrCpy $Failed "0"
FunctionEnd

; Which Windows is this, and can the video engine run on it? Sets $Companion to 1 with the reason when it can't.
Function DetectWindows
  ReadRegStr $1 HKLM "SOFTWARE\Microsoft\Windows NT\CurrentVersion" "CurrentBuildNumber"
  ${If} ${IsWin7}
    StrCpy $WindowsName "Windows 7"
  ${ElseIf} ${IsWin8}
    StrCpy $WindowsName "Windows 8"
  ${ElseIf} ${IsWin8.1}
    StrCpy $WindowsName "Windows 8.1"
  ${ElseIf} ${AtLeastBuild} 22000
    StrCpy $WindowsName "Windows 11"
  ${ElseIf} ${AtLeastWin10}
    StrCpy $WindowsName "Windows 10"
  ${Else}
    StrCpy $WindowsName "an older Windows"
  ${EndIf}
  ${IfNot} ${AtLeastWin10}
    StrCpy $CompanionWhy "This PC has $WindowsName. The video and AI programs ${APP} is made of no longer start on it (they need Windows 10 or 11)."
    StrCpy $Companion "1"
  ${ElseIfNot} ${AtLeastBuild} 14393
    StrCpy $CompanionWhy "This PC has an early Windows 10 (build $1). Install the Windows updates to run ${APP} here (version 1607 or later)."
    StrCpy $Companion "1"
  ${ElseIfNot} ${RunningX64}
    StrCpy $CompanionWhy "This PC has a 32-bit Windows. ${APP}'s video engine needs a 64-bit Windows 10 or 11."
    StrCpy $Companion "1"
  ${ElseIf} ${IsNativeARM64}
    StrCpy $CompanionWhy "This PC has an ARM processor. ${APP}'s video engine needs an Intel or AMD processor."
    StrCpy $Companion "1"
  ${EndIf}
FunctionEnd

Function SkipWhenCompanion
  ${If} $Companion == "1"
    Abort
  ${EndIf}
FunctionEnd

Function CompanionPage
  ${If} $Companion != "1"
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Use ${APP} from this PC" "${APP} runs on another PC at home; this PC opens it."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 28u "$CompanionWhy"
  Pop $0
  ${NSD_CreateLabel} 0 30u 100% 44u "You can still use all of it from here: install ${APP} on a PC with Windows 10 or 11 in the same home network. There, open Settings, Other PCs and apps, and turn on $\"Let other devices on this network connect$\". Type the address it shows below:"
  Pop $0
  ${NSD_CreateText} 0 78u 70% 13u "$CompanionAddress"
  Pop $AddressBox
  ${NSD_SetFocus} $AddressBox
  GetDlgItem $0 $HWNDPARENT 3  ; "Back" has nothing to go back to: this is the first page here
  EnableWindow $0 0
  ${NSD_CreateLabel} 0 95u 100% 10u "For example  192.168.1.20:38110"
  Pop $0
  ${NSD_CreateLabel} 0 112u 100% 20u "Setup only adds a ${APP} shortcut. The first time it opens, it asks for the code shown in the same place."
  Pop $0
  nsDialogs::Show
FunctionEnd

; "http://192.168.1.20:38110/", "192.168.1.20" and "my-pc" all become "192.168.1.20:38110". "" when it can't be an address.
Function CleanAddress
  ${WordReplace} "$CompanionAddress" " " "" "+" $CompanionAddress
  ${WordReplace} "$CompanionAddress" "http://" "" "+" $CompanionAddress
  ${WordReplace} "$CompanionAddress" "/" "" "+" $CompanionAddress
  StrLen $0 $CompanionAddress
  StrCpy $1 0
  StrCpy $3 "0"
  ${DoWhile} $1 < $0
    StrCpy $2 $CompanionAddress 1 $1
    ${If} $2 == ":"
      StrCpy $3 "1"
    ${EndIf}
    ; letters, digits, dots, dashes and one port: nothing else belongs in the address of a PC at home
    ${WordFind} "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-:_" "$2" "E+1{" $4
    ${If} ${Errors}
      StrCpy $CompanionAddress ""
      Return
    ${EndIf}
    IntOp $1 $1 + 1
  ${Loop}
  StrCpy $2 $CompanionAddress 1 -1
  ${If} $2 == ":"  ; a port without a number, or only "http:"
    StrCpy $CompanionAddress ""
  ${EndIf}
  ${If} $CompanionAddress != ""
  ${AndIf} $3 == "0"
    StrCpy $CompanionAddress "$CompanionAddress:38110"
  ${EndIf}
FunctionEnd

Function CompanionLeave
  ${NSD_GetText} $AddressBox $CompanionAddress
  Call CleanAddress
  ${If} $CompanionAddress == ""
    MessageBox MB_ICONEXCLAMATION "Type the address shown on the PC that runs ${APP}, for example 192.168.1.20:38110."
    Abort
  ${EndIf}
FunctionEnd

Function SkipFinishOnFailure
  ${If} $Failed == "1"
    Abort
  ${EndIf}
FunctionEnd

Function OptionsPage
  ${If} $Companion == "1"
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Options" "Choose how you want to start ${APP}."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateCheckbox} 0 0 100% 12u "Create a desktop shortcut"
  Pop $DesktopBox
  ${NSD_SetState} $DesktopBox $WantDesktop
  ${NSD_CreateCheckbox} 0 20u 100% 12u "Start ${APP} in the background when I sign in to Windows"
  Pop $AutostartBox
  ${NSD_SetState} $AutostartBox $WantAutostart
  ${NSD_CreateLabel} 12u 34u 95% 36u "Recommended if you schedule Instagram posts or use watched folders: those need ${APP} running. Public YouTube posts you schedule go out even when the PC is off."
  Pop $0
  nsDialogs::Show
FunctionEnd

Function OptionsLeave
  ${NSD_GetState} $DesktopBox $WantDesktop
  ${NSD_GetState} $AutostartBox $WantAutostart
FunctionEnd

; Runs one install.ps1 step, streaming its output into the details list.
!macro Step NAME TEXT
  ${If} $Failed == "0"
    DetailPrint "${TEXT}"
    nsExec::ExecToLog '${PS} "$INSTDIR\app\installer\windows\scripts\install.ps1" -Step ${NAME} -InstallDir "$INSTDIR"'
    Pop $0
    ${If} $0 != "0"
      StrCpy $Failed "1"
      DetailPrint "Setup stopped at: ${TEXT} (exit code $0)"
    ${EndIf}
  ${EndIf}
!macroend

Section "CLIPFORGE" SecMain
  CreateDirectory "$INSTDIR"
  ${If} $Companion == "1"
    Call CleanAddress
    ${If} $CompanionAddress == ""
      StrCpy $Failed "1"
      SetErrorLevel 2
      DetailPrint "No usable address of the PC that runs ${APP} was given."
      Abort
    ${EndIf}
    DetailPrint "$CompanionWhy"
    DetailPrint "Adding a shortcut to ${APP} at http://$CompanionAddress"
    SetOutPath "$INSTDIR"
    File "clipforge.ico"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateDirectory "$SMPROGRAMS\${APP}"
    StrCpy $0 "$SMPROGRAMS\${APP}\${APP}.url"
    Call WriteAddressShortcut
    StrCpy $0 "$DESKTOP\${APP}.url"
    Call WriteAddressShortcut
    CreateShortCut "$SMPROGRAMS\${APP}\Uninstall ${APP}.lnk" "$INSTDIR\Uninstall.exe"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP} (opens another PC's ${APP})"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${APP}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\clipforge.ico"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${UNINSTALL_KEY}" "Companion" "$CompanionAddress"
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
    DetailPrint "Done. Open ${APP} from the desktop."
    Return
  ${EndIf}
  ; This PC used another PC's CLIPFORGE before (its Windows was updated since): that shortcut goes.
  Delete "$DESKTOP\${APP}.url"
  Delete "$SMPROGRAMS\${APP}\${APP}.url"
  DeleteRegValue HKCU "${UNINSTALL_KEY}" "Companion"
  DetailPrint "$WindowsName, 64-bit: installing the whole ${APP}"
  ClearErrors
  FileOpen $0 "$INSTDIR\write-test.tmp" w
  ${If} ${Errors}
    MessageBox MB_ICONSTOP "Setup can't write to $INSTDIR (an older version may have been installed there with administrator rights).$\r$\n$\r$\nRun setup again and choose another folder, for example $LOCALAPPDATA\ClipForge." /SD IDOK
    StrCpy $Failed "1"
    Abort
  ${EndIf}
  FileClose $0
  Delete "$INSTDIR\write-test.tmp"
  SetOutPath "$INSTDIR"
  ; An update: stop the running CLIPFORGE (this or an older version) before its files are replaced.
  ${If} ${FileExists} "$INSTDIR\app\installer\windows\scripts\clipforge.ps1"
    DetailPrint "Stopping the running ${APP}…"
    nsExec::ExecToLog '${PS} ${LAUNCHER} stop -NoWindow'
    Pop $0
  ${EndIf}

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ${If} "$EXEPATH" != "$INSTDIR\setup.exe"
    CopyFiles /SILENT "$EXEPATH" "$INSTDIR\setup.exe"
  ${EndIf}
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${APP}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\clipforge.ico"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "DesktopShortcut" $WantDesktop
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "Autostart" $WantAutostart

  DetailPrint "Copying ${APP}…"
  RMDir /r "$INSTDIR\app"
  SetOutPath "$INSTDIR\app"
  File /r "${PAYLOAD}\*.*"
  SetOutPath "$INSTDIR"
  File "clipforge.ico"

  !insertmacro Step "preflight" "Step 1 of 6: checking this PC"
  !insertmacro Step "previous" "Step 2 of 6: stopping a running ${APP}"
  ${If} ${FileExists} "$INSTDIR\previous-linux-version"
    MessageBox MB_YESNO|MB_ICONQUESTION "An older ${APP} that ran in a Linux environment (WSL) is on this PC. The new ${APP} doesn't need it.$\r$\n$\r$\nDelete it, with its projects and settings? (They are not moved over. Choose No to keep it for now; it stays stopped.)" /SD IDNO IDNO keep_previous
      !insertmacro Step "remove-previous" "Removing the older, Linux-based ${APP}"
    keep_previous:
  ${EndIf}
  !insertmacro Step "runtime" "Step 3 of 6: downloading Python and ${APP}'s components (about 1.2 GB, 5–15 minutes)"
  !insertmacro Step "setup" "Step 4 of 6: creating ${APP}'s database"
  !insertmacro Step "models" "Step 5 of 6: downloading the AI models (1.6 GB speech model, with progress)"

  ${If} $Failed == "1"
    Goto failed  ; no shortcuts to something that isn't installed yet
  ${EndIf}

  ; Shortcuts
  CreateDirectory "$SMPROGRAMS\${APP}"
  CreateShortCut "$SMPROGRAMS\${APP}\${APP}.lnk" "powershell.exe" '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File ${LAUNCHER} open' "$INSTDIR\clipforge.ico" 0 SW_SHOWMINIMIZED
  CreateShortCut "$SMPROGRAMS\${APP}\Stop ${APP}.lnk" "powershell.exe" '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File ${LAUNCHER} stop' "$INSTDIR\clipforge.ico" 0 SW_SHOWMINIMIZED
  CreateShortCut "$SMPROGRAMS\${APP}\${APP} watched folders.lnk" "$VIDEOS\ClipForge"  ; the Videos folder, wherever it is
  CreateShortCut "$SMPROGRAMS\${APP}\Uninstall ${APP}.lnk" "$INSTDIR\Uninstall.exe"
  ${If} $WantDesktop == ${BST_CHECKED}
    CreateShortCut "$DESKTOP\${APP}.lnk" "powershell.exe" '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File ${LAUNCHER} open' "$INSTDIR\clipforge.ico" 0 SW_SHOWMINIMIZED
  ${Else}
    Delete "$DESKTOP\${APP}.lnk"
  ${EndIf}
  ${If} $WantAutostart == ${BST_CHECKED}
    CreateShortCut "$SMSTARTUP\${APP}.lnk" "powershell.exe" '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File ${LAUNCHER} start' "$INSTDIR\clipforge.ico" 0 SW_SHOWMINIMIZED
  ${Else}
    Delete "$SMSTARTUP\${APP}.lnk"
  ${EndIf}

  !insertmacro Step "start" "Step 6 of 6: starting ${APP}"
  failed:
  ${If} $Failed == "1"
    MessageBox MB_ICONSTOP "Setup could not finish. The details are listed above and saved in $INSTDIR\install.log.$\r$\n$\r$\nRunning setup again continues where it stopped." /SD IDOK
    SetDetailsView show
    Abort
  ${EndIf}
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "EstimatedSize" $0
  DetailPrint "Done. ${APP} is running at http://localhost:3000"
SectionEnd

; $0: the shortcut's file. An internet shortcut opens in the PC's own browser on every Windows.
Function WriteAddressShortcut
  WriteINIStr "$0" "InternetShortcut" "URL" "http://$CompanionAddress/"
  WriteINIStr "$0" "InternetShortcut" "IconFile" "$INSTDIR\clipforge.ico"
  WriteINIStr "$0" "InternetShortcut" "IconIndex" "0"
  FlushINI "$0"
FunctionEnd

Function OpenClipForge
  ${If} $Companion == "1"
    ExecShell "open" "http://$CompanionAddress/"
    Return
  ${EndIf}
  ; CLIPFORGE is already running (setup's last step waited for it). Explorer opens the address in
  ; the default browser.
  Exec '"$WINDIR\explorer.exe" "http://localhost:3000"'
FunctionEnd

Section "Uninstall"
  ReadRegStr $1 HKCU "${UNINSTALL_KEY}" "Companion"
  ${If} $1 != ""
    ; only a shortcut to another PC was installed here
    Delete "$SMPROGRAMS\${APP}\*.url"
    Delete "$SMPROGRAMS\${APP}\*.lnk"
    RMDir "$SMPROGRAMS\${APP}"
    Delete "$DESKTOP\${APP}.url"
    Delete "$INSTDIR\clipforge.ico"
    Delete "$INSTDIR\Uninstall.exe"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    RMDir "$INSTDIR"
    Return
  ${EndIf}
  DetailPrint "Stopping ${APP}…"
  nsExec::ExecToLog '${PS} ${LAUNCHER} stop -NoWindow'
  Pop $0
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete everything ${APP} stored — your projects, clips, settings and connected accounts?$\r$\n$\r$\nChoose No to keep them for a later re-install. Your Videos\ClipForge folder is never deleted." /SD IDNO IDNO keep
    DetailPrint "Deleting ${APP}'s data…"
    RMDir /r "$INSTDIR\data"
    RMDir /r "$INSTDIR\logs"
    Delete "$INSTDIR\config.env"
  keep:
  Delete "$SMPROGRAMS\${APP}\*.lnk"
  RMDir "$SMPROGRAMS\${APP}"
  Delete "$DESKTOP\${APP}.lnk"
  Delete "$SMSTARTUP\${APP}.lnk"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\run"
  Delete "$INSTDIR\setup.exe"
  Delete "$INSTDIR\clipforge.ico"
  Delete "$INSTDIR\install.log"
  Delete "$INSTDIR\Uninstall.exe"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  RMDir "$INSTDIR"
SectionEnd
