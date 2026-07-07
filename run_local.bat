@echo off
REM Milvus Knowledge Base Application - Local Development Script (Windows)
REM This script sets up and runs the application locally on Windows

echo ==========================================
echo Milvus Knowledge Base - Local Setup
echo ==========================================
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo X Python 3 is not installed. Please install Python 3.11 or higher.
    pause
    exit /b 1
)

echo √ Python 3 found
python --version
echo.

REM Check if .env file exists
if not exist .env (
    echo X .env file not found!
    echo Please create a .env file with your credentials.
    pause
    exit /b 1
)

echo √ .env file found
echo.

REM Create virtual environment if it doesn't exist
if not exist .venv (
    echo Creating virtual environment...
    python -m venv .venv
    echo √ Virtual environment created
) else (
    echo √ Virtual environment already exists
)
echo.

REM Activate virtual environment
echo Activating virtual environment...
call .venv\Scripts\activate.bat
echo √ Virtual environment activated
echo.

REM Install/upgrade pip
echo Upgrading pip...
python -m pip install --upgrade pip >nul 2>&1
echo √ pip upgraded
echo.

REM Install dependencies
echo Installing dependencies...
pip install -r requirements.txt
echo √ Dependencies installed
echo.

REM Run the application
echo ==========================================
echo Starting Milvus Knowledge Base Application
echo ==========================================
echo.
echo Application will be available at: http://localhost:8080
echo Press Ctrl+C to stop the application
echo.

python app.py

@REM Made with Bob
