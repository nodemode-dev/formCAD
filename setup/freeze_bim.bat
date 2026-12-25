@echo off
setlocal
cd /d "%~dp0..\bim"
if not exist venv\Scripts\activate.bat ( echo [formCAD] BIM venv missing, run formCAD.bat install-bim & exit /b 1 )
call venv\Scripts\activate.bat
python -c "import PyInstaller" >nul 2>nul || ( pip install pyinstaller==6.22.3 || exit /b 1 )
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
set "notes="
setlocal enabledelayedexpansion
for /f "eol=# tokens=1 delims==" %%p in (requirements_bim.lock) do set "notes=!notes! --copy-metadata %%p"
pyinstaller --noconfirm --clean --onedir --name formcad-bim --distpath dist --workpath build --specpath build --paths . --collect-all ifcopenshell --collect-all ifctester --collect-all bcf --collect-all ifcdiff --collect-all ifcclash --collect-all ifccsv --hidden-import bim_methods --hidden-import bim_exchange --hidden-import bim_build --hidden-import bim_coord --hidden-import bim_site --exclude-module tkinter --exclude-module ifctester.web --exclude-module ifctester.webapp --exclude-module readline --exclude-module _gdbm --exclude-module _dbm --exclude-module dbm.gnu --exclude-module dbm.ndbm !notes! formcad_bim.py || exit /b 1
python -I ..\setup\check_frozen.py dist\formcad-bim || exit /b 1
if exist dist\formcad-bim\_internal\ifctester\webapp rmdir /s /q dist\formcad-bim\_internal\ifctester\webapp
del /q dist\formcad-bim\_internal\ifcopenshell\*wgpu_native* >nul 2>nul
del /q dist\formcad-bim\_internal\ifcopenshell\ifcopenshell_geometry_kernel_cgal*.dll dist\formcad-bim\_internal\ifcopenshell\ifcopenshell_geometry_svgfill*.dll >nul 2>nul
dist\formcad-bim\formcad-bim.exe --selfcheck || ( echo [formCAD] the frozen BIM worker failed its selfcheck & exit /b 1 )
(echo {"id":1,"method":"hello","params":{}}& echo {"id":2,"method":"shutdown","params":{}}) | dist\formcad-bim\formcad-bim.exe | findstr /c:"result" >nul || ( echo [formCAD] the frozen BIM worker did not answer hello & exit /b 1 )
echo [formCAD] BIM worker folder ready: bim\dist\formcad-bim, ship it from formai-binaries as a GPL archive, never inside the app
exit /b 0
