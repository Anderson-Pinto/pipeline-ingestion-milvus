#!/bin/bash

# Milvus Knowledge Base Application - Local Development Script
# This script sets up and runs the application locally

set -e

echo "=========================================="
echo "Milvus Knowledge Base - Local Setup"
echo "=========================================="
echo ""

# Check if Python is installed
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 is not installed. Please install Python 3.11 or higher."
    exit 1
fi

echo "✓ Python 3 found: $(python3 --version)"
echo ""

# Check if .env file exists
if [ ! -f .env ]; then
    echo "❌ .env file not found!"
    echo "Please create a .env file with your credentials."
    echo "You can copy .env.example if available."
    exit 1
fi

echo "✓ .env file found"
echo ""

# Create virtual environment if it doesn't exist
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
    echo "✓ Virtual environment created"
else
    echo "✓ Virtual environment already exists"
fi
echo ""

# Activate virtual environment
echo "Activating virtual environment..."
source .venv/bin/activate
echo "✓ Virtual environment activated"
echo ""

# Install/upgrade pip
echo "Upgrading pip..."
pip install --upgrade pip > /dev/null 2>&1
echo "✓ pip upgraded"
echo ""

# Install dependencies
echo "Installing dependencies..."
pip install -r requirements.txt
echo "✓ Dependencies installed"
echo ""

# Run the application
echo "=========================================="
echo "Starting Milvus Knowledge Base Application"
echo "=========================================="
echo ""
echo "Application will be available at: http://localhost:8080"
echo "Press Ctrl+C to stop the application"
echo ""

python app.py

# Made with Bob
