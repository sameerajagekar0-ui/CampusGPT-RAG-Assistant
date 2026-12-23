@echo off
title CampusGPT Server
echo ============================================
echo   Starting CampusGPT - College RAG Assistant
echo ============================================

if not exist "venv\Scripts\activate.bat" (
    echo [ERROR] Virtual environment not found!
    echo Run: python -m venv venv
    pause
    exit /b 1
)

call venv\Scripts\activate.bat
echo Opening browser at http://127.0.0.1:8000 ...
start "" http://127.0.0.1:8000
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
pause
