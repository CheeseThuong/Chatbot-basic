@echo off
cd /d "%~dp0"
title TBD Backend
chcp 65001 >nul
echo ========================================
echo   TBD RAG Chatbot - Backend (FastAPI)
echo   URL: http://localhost:8001
echo   Docs: http://localhost:8001/api/docs
echo ========================================
echo.
call "%~dp0backend\venv\Scripts\activate.bat"
cd /d "%~dp0backend"
uvicorn app.main:app --host 0.0.0.0 --port 8001
pause
