@echo off
setlocal
cd /d "%~dp0.."
set "ROOT=%cd%"
if not exist backend\venv\Scripts\activate.bat ( echo [formCAD] engine venv missing, run formCAD.bat install & exit /b 1 )
call backend\venv\Scripts\activate.bat
python -c "import PyInstaller" >nul 2>nul || ( echo [formCAD] PyInstaller missing, run formCAD.bat install-desktop & exit /b 1 )
if not exist frontend\dist\index.html ( call setup\build_frontend.bat || exit /b 1 )
cd backend
set "EXTRA= --hidden-import winpty --collect-binaries winpty"
if exist "%ROOT%\setup\pyi_hooks" set EXTRA=%EXTRA% --additional-hooks-dir "%ROOT%\setup\pyi_hooks"
if exist "%ROOT%\backend\app\data" set EXTRA=%EXTRA% --add-data "%ROOT%\backend\app\data;app\data"
if exist build\pyinstaller rmdir /s /q build\pyinstaller
if exist dist-engine rmdir /s /q dist-engine
set "PYTHONPATH=%ROOT%\backend;%PYTHONPATH%"
pyinstaller --noconfirm --clean --onedir --name formcad-engine --distpath dist-engine --workpath build\pyinstaller --specpath build\pyinstaller --add-data "%ROOT%\frontend\dist;frontend_dist" --add-data "%ROOT%\THIRD-PARTY-NOTICES.txt;." --paths "%ROOT%\backend" --collect-submodules app --collect-submodules uvicorn --collect-submodules keyring --hidden-import numpy --hidden-import ezdxf --hidden-import scipy.optimize --hidden-import scipy.spatial --hidden-import scipy.sparse.csgraph --hidden-import scipy.ndimage --hidden-import pyclipper --collect-submodules fontTools --collect-all skfem --collect-all uharfbuzz --hidden-import manifold3d --collect-all fast_simplification --collect-all blake3 --collect-all pypdfium2 --collect-all pypdfium2_raw --collect-binaries cryptography --hidden-import sqlite3 --hidden-import mujoco --collect-binaries mujoco --exclude-module readline --exclude-module _gdbm --exclude-module _dbm --exclude-module dbm.gnu --exclude-module dbm.ndbm %EXTRA% "%ROOT%\backend\formcad_engine.py" || exit /b 1
python -I ..\setup\check_frozen.py dist-engine\formcad-engine --engine || exit /b 1
if exist "%ROOT%\src-tauri\engine" rmdir /s /q "%ROOT%\src-tauri\engine"
xcopy /e /i /y /q dist-engine\formcad-engine "%ROOT%\src-tauri\engine" >nul || exit /b 1
copy /y "%ROOT%\apps\form-app.json" "%ROOT%\src-tauri\engine\form-app.json" >nul || exit /b 1
"%ROOT%\src-tauri\engine\formcad-engine.exe" --selfcheck || exit /b 1
echo [formCAD] engine folder ready: %ROOT%\src-tauri\engine
exit /b 0
