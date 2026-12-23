!define FORMCAD_MODEL "FormCAD.Model"

!macro FORMCAD_EACH_TYPE DO
  !insertmacro ${DO} "dxf"
  !insertmacro ${DO} "dwg"
  !insertmacro ${DO} "dwt"
  !insertmacro ${DO} "ifc"
  !insertmacro ${DO} "ifczip"
  !insertmacro ${DO} "ifcxml"
  !insertmacro ${DO} "step"
  !insertmacro ${DO} "stp"
  !insertmacro ${DO} "iges"
  !insertmacro ${DO} "igs"
  !insertmacro ${DO} "3dm"
  !insertmacro ${DO} "sldprt"
  !insertmacro ${DO} "sldasm"
  !insertmacro ${DO} "slddrw"
  !insertmacro ${DO} "rvt"
  !insertmacro ${DO} "rfa"
  !insertmacro ${DO} "rte"
  !insertmacro ${DO} "skp"
  !insertmacro ${DO} "gh"
  !insertmacro ${DO} "ghx"
  !insertmacro ${DO} "x_t"
  !insertmacro ${DO} "x_b"
  !insertmacro ${DO} "xmt_txt"
  !insertmacro ${DO} "xmt_bin"
  !insertmacro ${DO} "sat"
  !insertmacro ${DO} "sab"
  !insertmacro ${DO} "jt"
  !insertmacro ${DO} "stl"
  !insertmacro ${DO} "obj"
  !insertmacro ${DO} "3mf"
  !insertmacro ${DO} "glb"
  !insertmacro ${DO} "gltf"
  !insertmacro ${DO} "ply"
  !insertmacro ${DO} "svg"
!macroend

!macro FORMCAD_OFFER EXT
  WriteRegStr SHCTX "Software\Classes\.${EXT}\OpenWithProgids" "${FORMCAD_MODEL}" ""
  WriteRegStr SHCTX "Software\Classes\Applications\${MAINBINARYNAME}.exe\SupportedTypes" ".${EXT}" ""
!macroend

!macro FORMCAD_WITHDRAW EXT
  DeleteRegValue SHCTX "Software\Classes\.${EXT}\OpenWithProgids" "${FORMCAD_MODEL}"
!macroend

!macro FORMCAD_GIVE_BACK EXT CLASS
  ReadRegStr $0 SHCTX "Software\Classes\.${EXT}" ""
  StrCmp $0 "${CLASS}" 0 +4
    ReadRegStr $1 SHCTX "Software\Classes\.${EXT}" "${CLASS}_backup"
    WriteRegStr SHCTX "Software\Classes\.${EXT}" "" "$1"
    DeleteRegValue SHCTX "Software\Classes\.${EXT}" "${CLASS}_backup"
!macroend

!macro NSIS_HOOK_POSTINSTALL
  !insertmacro FORMCAD_GIVE_BACK "dxf" "DXF Drawing"
  !insertmacro FORMCAD_GIVE_BACK "ifc" "IFC Model"
  !insertmacro FORMCAD_GIVE_BACK "ifczip" "IFC Model"
  DeleteRegKey SHCTX "Software\Classes\DXF Drawing"
  DeleteRegKey SHCTX "Software\Classes\IFC Model"
  WriteRegStr SHCTX "Software\Classes\${FORMCAD_MODEL}" "" "Drawing or model"
  WriteRegStr SHCTX "Software\Classes\${FORMCAD_MODEL}\shell\open\command" "" "$\"$INSTDIR\${MAINBINARYNAME}.exe$\" $\"%1$\""
  WriteRegStr SHCTX "Software\Classes\Applications\${MAINBINARYNAME}.exe" "FriendlyAppName" "${PRODUCTNAME}"
  WriteRegStr SHCTX "Software\Classes\Applications\${MAINBINARYNAME}.exe\shell\open\command" "" "$\"$INSTDIR\${MAINBINARYNAME}.exe$\" $\"%1$\""
  !insertmacro FORMCAD_EACH_TYPE FORMCAD_OFFER
  System::Call 'shell32::SHChangeNotify(i 0x8000000, i 0, i 0, i 0)'
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  !insertmacro FORMCAD_EACH_TYPE FORMCAD_WITHDRAW
  DeleteRegKey SHCTX "Software\Classes\${FORMCAD_MODEL}"
  DeleteRegKey SHCTX "Software\Classes\Applications\${MAINBINARYNAME}.exe"
  System::Call 'shell32::SHChangeNotify(i 0x8000000, i 0, i 0, i 0)'
!macroend

!macro NSIS_HOOK_PREINSTALL
  nsExec::Exec '"$SYSDIR\taskkill.exe" /F /T /IM formcad-engine.exe'
  Pop $0
  Sleep 800
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  nsExec::Exec '"$SYSDIR\taskkill.exe" /F /T /IM formcad-engine.exe'
  Pop $0
  Sleep 800
!macroend
