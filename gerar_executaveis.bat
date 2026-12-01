@echo off
rem Gera os executaveis do Assinador PDF - CBJ Signer.
rem Resultado em dist\ ; registro completo em build_log.txt
setlocal
cd /d "%~dp0"

set "LOG=%~dp0build_log.txt"
set "PY=%~dp0venv\Scripts\python.exe"

echo Gerando executaveis... (registro em build_log.txt)
echo ==== Inicio %date% %time% ==== > "%LOG%"

rem O ambiente "venv" pode estar quebrado (o Python que o criou foi
rem desinstalado). Sem executar esse Python, confere no pyvenv.cfg se ele
rem ainda existe; se nao existir, usa (ou cria) o ambiente "venv313".
call :venv_valido venv
if not errorlevel 1 goto :venv_ok
echo ---- venv quebrado: o Python que o criou nao existe mais; usando venv313 ---- >> "%LOG%"
set "PY=%~dp0venv313\Scripts\python.exe"
call :venv_valido venv313
if not errorlevel 1 goto :venv_ok
call :criar_venv313
if errorlevel 1 goto :falha

:venv_ok
echo ---- Python usado ---- >> "%LOG%"
"%PY%" --version >> "%LOG%" 2>&1
if errorlevel 1 goto :falha

echo ---- Instalando dependencias ---- >> "%LOG%"
"%PY%" -m pip install --disable-pip-version-check -r requirements-dev.txt >> "%LOG%" 2>&1
if errorlevel 1 goto :falha

echo ---- Testes ---- >> "%LOG%"
"%PY%" -m pytest -q tests >> "%LOG%" 2>&1
if errorlevel 1 goto :falha

for %%S in (interface.spec lancador.spec desinstalador.spec instalador.spec) do (
    echo ---- PyInstaller %%S ---- >> "%LOG%"
    "%PY%" -m PyInstaller --noconfirm --clean %%S >> "%LOG%" 2>&1
    if errorlevel 1 goto :falha
)

echo ---- Arquivos gerados ---- >> "%LOG%"
dir dist >> "%LOG%"
echo ==== SUCESSO %date% %time% ==== >> "%LOG%"
echo.
echo Concluido com sucesso. Executaveis na pasta dist\
timeout /t 8 >nul
exit /b 0

:venv_valido
if not exist "%~1\pyvenv.cfg" exit /b 1
set "HOME_PY="
for /f "tokens=1,* delims==" %%A in ('findstr /b /c:"home" "%~1\pyvenv.cfg"') do set "HOME_PY=%%B"
if not defined HOME_PY exit /b 1
set "HOME_PY=%HOME_PY:~1%"
if not exist "%HOME_PY%\python.exe" exit /b 1
exit /b 0

:criar_venv313
set "BASE=C:\Program Files\Python313\python.exe"
if not exist "%BASE%" (
    echo ERRO: Python nao encontrado em %BASE% >> "%LOG%"
    exit /b 1
)
if exist venv313 rmdir /s /q venv313
echo Criando venv313 com %BASE% >> "%LOG%"
"%BASE%" -m venv venv313 >> "%LOG%" 2>&1
exit /b %errorlevel%

:falha
echo ==== FALHOU %date% %time% ==== >> "%LOG%"
echo.
echo Ocorreu um erro. Veja build_log.txt
timeout /t 15 >nul
exit /b 1
