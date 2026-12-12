@echo off
rem Copiloto Inversor: instala lo necesario, levanta el servidor y abre la app en el navegador.
rem Uso: doble clic en este archivo. Para cerrar la app, cerrar esta ventana (o Ctrl+C).
chcp 65001 >nul
cd /d "%~dp0"
title Copiloto Inversor

where python >nul 2>nul
if errorlevel 1 (
  echo No se encontro Python. Instalar Python 3.11 o mas nuevo desde https://www.python.org/downloads/
  echo y marcar "Add python.exe to PATH" durante la instalacion.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creando el entorno de Python ^(solo la primera vez^)...
  python -m venv .venv
  if errorlevel 1 ( echo No se pudo crear el entorno .venv & pause & exit /b 1 )
)

echo [2/3] Instalando dependencias...
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 ( echo No se pudieron instalar las dependencias ^(revisar la conexion a internet^). & pause & exit /b 1 )

echo [3/3] Levantando la app en http://127.0.0.1:8000 ...
echo.
echo   - Se abre sola en el navegador en unos segundos.
echo   - Despues: boton "Conectar mi cuenta IOL" (arriba a la derecha) e iniciar sesion con tu cuenta.
echo   - Para cerrar la app: cerrar esta ventana o apretar Ctrl+C.
echo.
start "" /b cmd /c "timeout /t 4 /nobreak >nul & start "" http://127.0.0.1:8000/"
".venv\Scripts\python.exe" -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
if errorlevel 1 (
  echo.
  echo La app no pudo arrancar. Si dice que el puerto 8000 esta en uso, ya hay otra copia corriendo:
  echo cerrala o abri directamente http://127.0.0.1:8000
)
pause
