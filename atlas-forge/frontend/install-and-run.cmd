@echo off
echo =============================================
echo   Atlas Forge - Frontend Dev Server
echo =============================================
echo.
cd /d "%~dp0"

echo [1/2] Installing dependencies (first run only)...
npm install
echo.

echo [2/2] Starting dev server...
echo.
echo  UI will open at: http://localhost:5173
echo  (Backend not required - mock data is loaded)
echo.
echo  Press Ctrl+C to stop.
echo.
npm run dev
