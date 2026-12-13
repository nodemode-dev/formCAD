@echo off
setlocal
cd /d "%~dp0..\bim"
if not exist venv\Scripts\activate.bat ( echo [formCAD] BIM venv missing, run formCAD.bat install-bim & exit /b 1 )
call venv\Scripts\activate.bat
python -c "import PyInstaller" >nul 2>nul || ( pip install pyinstaller==6.22.3 || exit /b 1 )
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
pyinstaller --noconfirm --clean --onedir --name formcad-bim --distpath dist --workpath build --specpath build --paths . --collect-all ifcopenshell --collect-all ifctester --collect-all bcf --collect-all ifcdiff --collect-all ifcclash --collect-all ifccsv --hidden-import bim_methods --hidden-import bim_exchange --hidden-import bim_build --hidden-import bim_coord --hidden-import bim_site --exclude-module tkinter --exclude-module ifctester.web formcad_bim.py || exit /b 1
dist\formcad-bim\formcad-bim.exe --selfcheck || ( echo [formCAD] the frozen BIM worker failed its selfcheck & exit /b 1 )
(echo {"id":1,"method":"hello","params":{}}& echo {"id":2,"method":"shutdown","params":{}}) | dist\formcad-bim\formcad-bim.exe | findstr /c:"result" >nul || ( echo [formCAD] the frozen BIM worker did not answer hello & exit /b 1 )
echo [formCAD] BIM worker folder ready: bim\dist\formcad-bim, ship it from formai-binaries as a GPL archive, never inside the app
exit /b 0
