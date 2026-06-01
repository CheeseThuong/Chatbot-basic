@echo off
cd /d "%~dp0"
title TBD Frontend
chcp 65001 >nul
echo.
echo ========================================
echo   TBD RAG Chatbot - Frontend (Vite)
echo   URL: http://localhost:5173
echo ========================================
echo.
cd /d "%~dp0frontend"
npm run dev
pause
