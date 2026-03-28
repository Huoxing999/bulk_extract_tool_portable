@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

echo 正在构建 bulk_extract_tool.exe ...
echo.

set "PYTHON_EXE="
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" set "PYTHON_EXE=%LocalAppData%\Programs\Python\Python313\python.exe"
if not defined PYTHON_EXE if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set "PYTHON_EXE=%LocalAppData%\Programs\Python\Python312\python.exe"
if not defined PYTHON_EXE if exist "%LocalAppData%\Programs\Python\Python311\python.exe" set "PYTHON_EXE=%LocalAppData%\Programs\Python\Python311\python.exe"
if not defined PYTHON_EXE if exist "%LocalAppData%\Programs\Python\Python310\python.exe" set "PYTHON_EXE=%LocalAppData%\Programs\Python\Python310\python.exe"
if not defined PYTHON_EXE (
    where python >nul 2>nul
    if !errorlevel!==0 set "PYTHON_EXE=python"
)
if not defined PYTHON_EXE (
    where py >nul 2>nul
    if !errorlevel!==0 set "PYTHON_EXE=py"
)

if not defined PYTHON_EXE (
    echo 未找到可用的 Python，无法在本机打包 exe。
    echo 请先安装 Python 3，并勾选 Add Python to PATH。
    goto :end
)

echo 使用解释器：!PYTHON_EXE!
echo.

"!PYTHON_EXE!" -m pip install --upgrade pyinstaller
if errorlevel 1 (
    echo 安装 PyInstaller 失败。
    goto :end
)

if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist bulk_extract_tool.spec del /q bulk_extract_tool.spec

"!PYTHON_EXE!" -m PyInstaller --noconfirm --clean --noconsole --onefile --name bulk_extract_tool --add-binary "7zip\7z.exe;7zip" --add-binary "7zip\7z.dll;7zip" app.py
if errorlevel 1 (
    echo 打包失败。
    goto :end
)

echo.
echo 打包完成。
echo 输出目录：%~dp0dist\
echo 可执行文件：%~dp0dist\bulk_extract_tool.exe
echo.
echo 注意：程序已内置 7-Zip，无需目标机器额外安装 Python 或 7-Zip。

:end
echo.
pause
endlocal
