@echo off
REM Configura los 8 clones de submodulo tras clonar el meta-repo: remoto `upstream` = repo oficial
REM de GitHub (el clonado solo crea `origin`) y el core.autocrlf de cgimap. Idempotente. Ver CLAUDE.md.
setlocal
cd /d "%~dp0..\..\.."

REM EDATOS-5926: no toca el checkout de los submodulos a proposito: 'submodule update' los re-detacha
REM al commit fijado, asi que este script se puede relanzar a mitad de un evolutivo sin perder nada.
git submodule status | findstr /b /c:"-" >nul
if not errorlevel 1 (
  echo Hay submodulos sin inicializar. Ejecuta: git submodule update --init --recursive
  exit /b 1
)

call :upstream openstreetmap-website https://github.com/openstreetmap/openstreetmap-website.git
call :upstream iD                    https://github.com/openstreetmap/iD.git
call :upstream osmcha-django         https://github.com/OSMCha/osmcha-django.git
call :upstream osmcha-frontend       https://github.com/OSMCha/osmcha-frontend.git
call :upstream osmcha                https://github.com/OSMCha/osmcha.git
call :upstream osmx-adiff-builder    https://github.com/OSMCha/osmx-adiff-builder.git
call :upstream osm-seed              https://github.com/developmentseed/osm-seed.git
call :upstream openstreetmap-cgimap  https://github.com/zerebubuth/openstreetmap-cgimap.git

REM openstreetmap-cgimap ships no .gitattributes; on Windows it would otherwise inherit the global
REM core.autocrlf and check out CRLF (web/cgimap build directly from this working tree, see CLAUDE.md).
git -C openstreetmap-cgimap config core.autocrlf false

echo Hecho. Los 8 submodulos tienen 'origin' = fork GitLab y 'upstream' = GitHub oficial.
goto :eof

:upstream
git -C %1 remote get-url upstream >nul 2>&1
if errorlevel 1 (
  git -C %1 remote add upstream %2
) else (
  git -C %1 remote set-url upstream %2
)
echo   %1: upstream = %2
goto :eof
