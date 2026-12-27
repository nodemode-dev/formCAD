@echo off
setlocal
cd /d "%~dp0..\kernel"
set "ROOT=%~dp0.."
if not exist venv\Scripts\activate.bat ( echo [formCAD] kernel venv missing, run formCAD.bat install-kernel & exit /b 1 )
call venv\Scripts\activate.bat
python -c "import PyInstaller" >nul 2>nul || ( pip install pyinstaller==6.22.3 || exit /b 1 )
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
set "notes="
setlocal enabledelayedexpansion
for /f "delims=" %%p in ('python -I ..\setup\locked_packages.py requirements_kernel.lock') do set "notes=!notes! --copy-metadata %%p"
if not defined notes ( echo [formCAD] the packages of requirements_kernel.lock could not be listed & exit /b 1 )
pyinstaller --noconfirm --clean --onedir --name formcad-kernel --distpath dist --workpath build --specpath build --collect-all OCP --collect-all build123d --hidden-import scipy.spatial --exclude-module tkinter --exclude-module jedi --exclude-module parso --exclude-module readline --exclude-module _gdbm --exclude-module _dbm --exclude-module dbm.gnu --exclude-module dbm.ndbm !notes! formcad_kernel.py || exit /b 1
python -I ..\setup\check_frozen.py dist\formcad-kernel || exit /b 1
(echo {"id":1,"method":"hello","params":{}}& echo {"id":2,"method":"shutdown","params":{}}) | dist\formcad-kernel\formcad-kernel.exe | findstr /c:"result" >nul || ( echo [formCAD] the frozen kernel did not answer hello & exit /b 1 )
echo [formCAD] kernel folder ready: kernel\dist\formcad-kernel, ship it from formai-binaries, never inside the app
exit /b 0
