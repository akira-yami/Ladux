@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul

:: ============================================================================
:: zip-project.bat - Nen du an thanh file .zip, bo qua thu muc/file nang
:: Cach dung:
::   - Double-click vao file nay de tao file zip ngay trong thu muc du an.
::   - Hoac chay tu terminal:
::       zip-project.bat
::       zip-project.bat "D:\Backups\Ladux.zip"
::       zip-project.bat --no-pause
:: ============================================================================

set "NO_PAUSE=0"
set "CUSTOM_OUT="

for %%A in (%*) do (
    if /i "%%~A"=="--no-pause" (
        set "NO_PAUSE=1"
    ) else (
        if not defined CUSTOM_OUT set "CUSTOM_OUT=%%~A"
    )
)

:: Thu muc goc du an (thu muc chua file .bat nay, bo dau \ o cuoi)
set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"

for %%I in ("%PROJECT_DIR%") do set "PROJECT_NAME=%%~nxI"

:: Kiem tra tar.exe (co san tren Windows 10/11)
where tar.exe >nul 2>&1
if errorlevel 1 (
    echo [LOI] Khong tim thay tar.exe trong he thong. Can Windows 10/11 co san bsdtar.
    set "EXIT_CODE=1"
    goto :finish
)

:: Tao timestamp theo dinh dang yyyyMMdd_HHmmss (khong phu thuoc locale)
for /f "usebackq delims=" %%T in (`powershell -NoProfile -Command "Get-Date -Format 'yyyyMMdd_HHmmss'"`) do set "TIMESTAMP=%%T"
if not defined TIMESTAMP set "TIMESTAMP=backup"

if defined CUSTOM_OUT (
    set "OUT_ZIP=%CUSTOM_OUT%"
) else (
    set "OUT_ZIP=%PROJECT_DIR%\%PROJECT_NAME%_%TIMESTAMP%.zip"
)

:: Nen vao thu muc TEMP truoc de tranh OneDrive lock/dong bo giua chung va tranh tu nen chinh no
set "TEMP_ZIP=%TEMP%\%PROJECT_NAME%_%TIMESTAMP%_%RANDOM%.zip"
if exist "%TEMP_ZIP%" del /f /q "%TEMP_ZIP%" >nul 2>&1

echo ============================================================================
echo  Du an    : %PROJECT_NAME%
echo  Thu muc  : %PROJECT_DIR%
echo  File zip : %OUT_ZIP%
echo ============================================================================
echo Dang nen du an (da loai bo node_modules, .git, target, dist, output, logs...)...

pushd "%PROJECT_DIR%" >nul
if errorlevel 1 (
    echo [LOI] Khong the truy cap thu muc: %PROJECT_DIR%
    set "EXIT_CODE=1"
    goto :finish
)

tar.exe -a -c -f "%TEMP_ZIP%" ^
    --exclude="node_modules" ^
    --exclude=".git" ^
    --exclude="target" ^
    --exclude="dist" ^
    --exclude="build" ^
    --exclude="out" ^
    --exclude="output" ^
    --exclude=".test-tmp" ^
    --exclude="backups" ^
    --exclude=".idea" ^
    --exclude=".vscode" ^
    --exclude=".mvn" ^
    --exclude=".ua" ^
    --exclude=".agents" ^
    --exclude=".kiro" ^
    --exclude="mcps" ^
    --exclude=".cache" ^
    --exclude=".vite" ^
    --exclude=".next" ^
    --exclude=".nuxt" ^
    --exclude=".turbo" ^
    --exclude=".gradle" ^
    --exclude="coverage" ^
    --exclude="__pycache__" ^
    --exclude=".venv" ^
    --exclude="venv" ^
    --exclude="*.log" ^
    --exclude="*.zip" ^
    --exclude="*.7z" ^
    --exclude="*.rar" ^
    --exclude="*.tar" ^
    --exclude="*.gz" ^
    --exclude="*.tmp" ^
    --exclude="*.bak" ^
    --exclude="repomix-output.xml" ^
    --exclude=".DS_Store" ^
    --exclude="Thumbs.db" ^
    .

set "TAR_EXIT=%ERRORLEVEL%"
popd >nul

if not "%TAR_EXIT%"=="0" (
    echo [LOI] Qua trinh nen that bai ^(ma loi: %TAR_EXIT%^).
    if exist "%TEMP_ZIP%" del /f /q "%TEMP_ZIP%" >nul 2>&1
    set "EXIT_CODE=%TAR_EXIT%"
    goto :finish
)

:: Tao thu muc dich neu nguoi dung truyen duong dan tuy chinh chua ton tai
for %%F in ("%OUT_ZIP%") do (
    if not exist "%%~dpF" mkdir "%%~dpF" >nul 2>&1
)

move /y "%TEMP_ZIP%" "%OUT_ZIP%" >nul
if errorlevel 1 (
    echo [LOI] Khong the di chuyen file zip tu "%TEMP_ZIP%" den "%OUT_ZIP%".
    set "EXIT_CODE=1"
    goto :finish
)

for %%F in ("%OUT_ZIP%") do set "ZIP_BYTES=%%~zF"
for /f "usebackq delims=" %%S in (`powershell -NoProfile -Command "[math]::Round(%ZIP_BYTES% / 1MB, 2)"`) do set "ZIP_MB=%%S"

echo.
echo [THANH CONG] Da tao file zip:
echo   %OUT_ZIP%
echo   Kich thuoc: %ZIP_MB% MB ^(%ZIP_BYTES% bytes^)
set "EXIT_CODE=0"

:finish
if "%NO_PAUSE%"=="0" (
    echo.
    pause
)
endlocal & exit /b %EXIT_CODE%
