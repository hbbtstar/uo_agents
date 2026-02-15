#!/bin/bash
# UO Agents - Quick start script

set -e

cd "$(dirname "$0")"

echo "=========================================="
echo "  UO Agents - Coordinator"
echo "=========================================="

# Check for Python
if ! command -v python3 &> /dev/null; then
    echo "ERROR: Python 3 not found. Please install Python 3.10+"
    exit 1
fi

# Check for virtual environment
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

# Activate venv
source venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
pip install -q -r requirements.txt

# Check for Ollama
echo ""
echo "Checking Ollama..."
if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
    echo "✓ Ollama is running"

    # Check for models
    if curl -s http://localhost:11434/api/tags | grep -q "qwen2.5"; then
        echo "✓ Qwen model found"
    else
        echo "⚠ Qwen model not found. Run:"
        echo "  ollama pull qwen2.5:0.5b-instruct"
    fi
else
    echo "⚠ Ollama not running. Start it with:"
    echo "  ollama serve"
fi

echo ""
echo "=========================================="

# Parse arguments
if [ "$1" == "--test" ]; then
    echo "Running in TEST MODE..."
    python3 coordinator/main.py --test
else
    echo "Starting coordinator server..."
    echo "Waiting for ClassicAssist bridges on port 9999"
    echo ""
    python3 coordinator/main.py
fi
