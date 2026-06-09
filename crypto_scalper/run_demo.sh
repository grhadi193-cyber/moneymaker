#!/bin/bash
# Convenience script to run the scalper in demo mode

set -e

echo "==================================="
echo "Crypto Scalper - Demo Mode"
echo "==================================="

# Check if .env exists
if [ ! -f .env ]; then
    echo "Warning: .env file not found. Copying from .env.example..."
    cp .env.example .env
    echo "Please edit .env with your API credentials before running."
    exit 1
fi

# Default values
SYMBOL=${SYMBOL:-BTCUSDT}
DURATION=${DURATION:-}

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --symbol)
            SYMBOL="$2"
            shift 2
            ;;
        --duration)
            DURATION="--duration $2"
            shift 2
            ;;
        --help)
            echo "Usage: ./run_demo.sh [--symbol SYMBOL] [--duration MINUTES]"
            echo ""
            echo "Options:"
            echo "  --symbol    Trading pair (default: BTCUSDT)"
            echo "  --duration  Run duration in minutes (default: indefinite)"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            exit 1
            ;;
    esac
done

echo "Symbol: $SYMBOL"
echo "Duration: ${DURATION:-indefinite}"
echo ""

# Run the scalper
python main.py --mode demo --symbol "$SYMBOL" $DURATION
