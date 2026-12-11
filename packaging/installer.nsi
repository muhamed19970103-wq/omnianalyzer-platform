; NSIS installer for OmniAnalyzer.
; Build after PyInstaller has produced dist\OmniAnalyzer\:
;   makensis packaging\installer.nsi
; Output: dist\OmniAnalyzer-Setup-0.1.7.exe

Unicode true
!define APPNAME "OmniAnalyzer"
; build-win.ps1 passes /DVERSION= from src/omni/__init__.py, so the setup file
; and the program cannot disagree about what version they are. The value below
; is the fallback for a hand-run makensis, and tests/test_packaging_completeness
; fails when it drifts from __version__.
!ifndef VERSION
  !define VERSION "0.1.7"
!endif
!define PUBLISHER "Muhamed Shedeed"
!define EXENAME "OmniAnalyzer.exe"

Name "${APPNAME} ${VERSION}"
OutFile "..\dist\OmniAnalyzer-Setup-${VERSION}.exe"
InstallDir "$PROGRAMFILES64\${APPNAME}"
InstallDirRegKey HKLM "Software\${APPNAME}" "InstallDir"
RequestExecutionLevel admin
SetCompressor /SOLID lzma

Page directory
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section "Install"
  ; The install is machine-wide, so the Start menu entry and the uninstaller
  ; go to the all-users locations rather than the installing user's profile.
  SetShellVarContext all
  ; An upgrade used to write over the old folder and leave behind every file the
  ; new version no longer ships, and a leftover module is the one that gets
  ; imported. The MSI removes the components it no longer has; this does the
  ; same. It clears only a folder that already holds this program, because the
  ; directory page lets the user point the install anywhere.
  IfFileExists "$INSTDIR\${EXENAME}" 0 no_previous_install
    RMDir /r "$INSTDIR"
  no_previous_install:
  SetOutPath "$INSTDIR"
  File /r "..\dist\OmniAnalyzer\*.*"

  CreateDirectory "$SMPROGRAMS\${APPNAME}"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk" "$INSTDIR\${EXENAME}"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\Uninstall ${APPNAME}.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\${EXENAME}"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "Software\${APPNAME}" "InstallDir" "$INSTDIR"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "DisplayName" "${APPNAME}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "DisplayIcon" "$INSTDIR\${EXENAME}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "UninstallString" "$INSTDIR\Uninstall.exe"
  WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "NoModify" 1
  WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext all
  Delete "$DESKTOP\${APPNAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APPNAME}"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}"
  DeleteRegKey HKLM "Software\${APPNAME}"
SectionEnd
