@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

if exist "%~dp0dist\bulk_extract_tool.exe" (
    start "" "%~dp0dist\bulk_extract_tool.exe"
    goto :end
)

if exist "%~dp0bulk_extract_tool.exe" (
    start "" "%~dp0bulk_extract_tool.exe"
    goto :end
)

echo 未找到可执行文件。
echo 请先运行 build_exe.bat 进行打包。

echo.
pause

:end
endlocal
