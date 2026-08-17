@echo off
echo ============================================
echo  EDITH - Installazione dipendenze
echo ============================================
echo.

python --version
if errorlevel 1 (
    echo ERRORE: Python non trovato. Installa Python 3.10+ da python.org
    pause
    exit /b 1
)

echo.
echo Installazione pacchetti...
pip install -r requirements.txt

echo.
echo ============================================
echo  Installazione completata!
echo  Avvia EDITH con: start_edith.bat
echo ============================================
pause
