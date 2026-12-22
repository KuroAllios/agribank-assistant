; Agribank Docling installer. Built by scripts\build.ps1 -Target docling:
;   makensis /DPAYLOAD=<docling.zip> /DOUTFILE=<setup.exe> /DVERSION=<x.y.z> installer.nsi
; The runtime (~2 GB) is carried as one zip, stored uncompressed (NSIS cannot hold more than 2 GB of
; data), and unpacked with Windows' own tar.exe. The chosen folder is recorded at
; HKCU\Software\Agribank\Docling InstallDir, where Agribank Assistant looks for it.
Unicode true
ManifestDPIAware true
!include MUI2.nsh
!include x64.nsh

!define NAME "Agribank Docling"
!define APP_KEY "Software\Agribank\Docling"
!define UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\AgribankDocling"

Name "${NAME}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Agribank Docling"
InstallDirRegKey HKCU "${APP_KEY}" "InstallDir"
RequestExecutionLevel user
SetCompress off
BrandingText "${NAME} ${VERSION}"

!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_TEXT "Đã cài ${NAME}.$\r$\n$\r$\nMở lại Agribank Assistant để bắt đầu đọc PDF, Word, Excel và bản scan."
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Vietnamese"

Section "Install"
  SetOutPath "$INSTDIR"
  ; An older copy: replace it whole (files still in use mean the app is open). Only our own
  ; folders are removed, whatever folder was chosen.
  ClearErrors
  RMDir /r "$INSTDIR\python"
  IfErrors 0 +2
    Abort "Không xóa được bản cũ: hãy đóng Agribank Assistant rồi chạy lại bộ cài."
  RMDir /r "$INSTDIR\models"

  DetailPrint "Đang chép tệp…"
  File "/oname=docling.zip" "${PAYLOAD}"
  DetailPrint "Đang giải nén (vài phút)…"
  ${DisableX64FSRedirection}
  nsExec::ExecToLog '"$WINDIR\System32\tar.exe" -xf "$INSTDIR\docling.zip" -C "$INSTDIR"'
  Pop $0
  ${EnableX64FSRedirection}
  Delete "$INSTDIR\docling.zip"
  StrCmp $0 "0" +2
    Abort "Giải nén thất bại (mã $0)."

  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "${APP_KEY}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST_KEY}" "Publisher" "Agribank"
  WriteRegStr HKCU "${UNINST_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINST_KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${UNINST_KEY}" "EstimatedSize" 2100000
SectionEnd

Section "Uninstall"
  ; Only what the installer put there: the folder may have been chosen as, say, F:\.
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\models"
  Delete "$INSTDIR\server.py"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINST_KEY}"
  DeleteRegKey HKCU "${APP_KEY}"
SectionEnd
