@echo off
REM Clonado de los forks ISTAC desde el GitLab interno (grupo istac/e-capturaGeo).
REM origin = fork GitLab, upstream = repo oficial de GitHub. Requiere credenciales del GitLab.
REM Rama = EDATOS-5784-Montaje_inicial_OSM donde existe (cambios propios), develop en el resto.
setlocal
set DEST=%1
if "%DEST%"=="" set DEST=.
mkdir "%DEST%" 2>nul
cd /d "%DEST%"
set GITLAB=https://git.arte-consultores.com/istac/e-capturaGeo
set EDATOS=EDATOS-5784-Montaje_inicial_OSM

call :clone openstreetmap-website develop   https://github.com/openstreetmap/openstreetmap-website.git
call :clone iD                    develop   https://github.com/openstreetmap/iD.git
call :clone osmcha-django         %EDATOS%  https://github.com/OSMCha/osmcha-django.git
call :clone osmcha-frontend       develop   https://github.com/OSMCha/osmcha-frontend.git
call :clone osmcha                develop   https://github.com/OSMCha/osmcha.git
call :clone osmx-adiff-builder    %EDATOS%  https://github.com/OSMCha/osmx-adiff-builder.git
call :clone osm-seed              %EDATOS%  https://github.com/developmentseed/osm-seed.git
call :clone openstreetmap-cgimap  develop   https://github.com/zerebubuth/openstreetmap-cgimap.git

REM openstreetmap-cgimap ships no .gitattributes; on Windows it would otherwise inherit the global
REM core.autocrlf and check out CRLF (web/cgimap build directly from this working tree, see CLAUDE.md).
git -C openstreetmap-cgimap config core.autocrlf false

echo Hecho. Forks clonados (origin=GitLab, upstream=GitHub).
goto :eof

:clone
git clone -b %2 %GITLAB%/%1.git %1
git -C %1 remote add upstream %3
goto :eof
