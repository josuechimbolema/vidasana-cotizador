@echo off
REM Backup de PostgreSQL (backcotizador) hacia backups\ (fuera de media: /media/ se sirve
REM publico sin autenticacion, un dump ahi seria descargable por cualquiera).
REM La password NO va en este archivo (repo versionado): definir PGPASSWORD en el entorno
REM antes de ejecutar, ej.  set PGPASSWORD=...  y luego  scripts\backup_db.bat
setlocal

if not defined PGPASSWORD (
  echo ERROR: definir la variable de entorno PGPASSWORD antes de ejecutar este script.
  exit /b 1
)

set PG_DUMP="C:\Program Files\PostgreSQL\15\bin\pg_dump.exe"
set PROJECT_DIR=%~dp0..
set BACKUP_DIR=%PROJECT_DIR%\backups

if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

REM Timestamp yyyyMMdd_HHmmss (independiente de configuracion regional)
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set TS=%%i

set OUTFILE=%BACKUP_DIR%\backcotizador_%TS%.dump

echo Generando backup en %OUTFILE% ...
%PG_DUMP% ^
  -h localhost ^
  -p 5432 ^
  -U postgres ^
  -d cotizadortenant ^
  -F c ^
  -b ^
  --no-owner ^
  --no-acl ^
  -f "%OUTFILE%"

if %ERRORLEVEL% equ 0 (
  echo Backup OK: %OUTFILE%
) else (
  echo ERROR: pg_dump fallo con codigo %ERRORLEVEL%
)

endlocal
exit /b %ERRORLEVEL%
