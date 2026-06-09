# Crypto Scalping System

A production-grade modular crypto scalping system with adaptive risk management, AI-augmented decision making, and robust execution on WEEX Futures.

## Features

- **Dual Timeframe Analysis**: 1m for entry timing, 3m for trend context
- **Floating Risk Engine**: Dynamic position sizing based on volatility, drawdown, and setup quality
- **AI Validation Gate**: Kimi K2.6 as regime classifier (not direct trigger)
- **Deterministic Strategy**: EMA trend filter + RSI reversal + volume confirmation
- **Production-Ready**: Modular architecture, structured logging, comprehensive error handling
- **Demo-First**: Runs on WEEX sim environment by default, safe for testing

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for detailed system design, data flow, risk model, and strategy logic.

## Quick Start

### 1. Installation

```bash
cd crypto_scalper
pip install -r requirements.txt
```

### 2. Configuration

Copy the example environment file and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env` with your:
- WEEX demo API credentials (get from WEEX dashboard)
- NVIDIA API key for Kimi access

### 3. Run in Demo Mode

```bash
python main.py --mode demo --symbol BTCUSDT
```

### 4. Run Backtest

```bash
python backtest.py --symbol BTCUSDT --days 30
```

## Project Structure

```
crypto_scalper/
├── config/           # Configuration loaders and defaults
├── src/
│   ├── core/         # Event loop and state management
│   ├── data/         # Market data fetching and indicators
│   ├── strategy/     # Signal generation and Kimi gate
│   ├── risk/         # Position sizing and portfolio tracking
│   ├── execution/    # WEEX API client and order management
│   └── utils/        # Logging, helpers, backtesting utilities
├── tests/            # Unit tests for each module
├── logs/             # Trading logs and journals
├── main.py           # Live trading entry point
├── backtest.py       # Backtesting entry point
└── run_demo.sh       # Convenience script
```

## Strategy Overview

### Entry Conditions (Long)
1. EMA(9) > EMA(21) on 3m timeframe
2. RSI(7) < 30 on 1m timeframe
3. Volume > 1.5× 20-period average
4. Bid-Ask spread < 0.05%
5. Kimi confirms LONG regime

### Exit Conditions
- Stop Loss: Entry ± (ATR × 1.5)
- Take Profit: Entry ± (ATR × 2.0)
- Time Exit: 15 minutes max hold
- Trailing stop to breakeven after 1R profit

### Risk Management
- Base risk: 1% per trade
- Volatility adjustment: 0.5× to 1.2×
- Drawdown throttle: Reduces size at 5%/10%/15% DD
- Daily loss limit: 3% hard stop
- Consecutive loss throttle: Reduces after 2+ losses

## Safety Features

- ✅ Max trades per day (configurable)
- ✅ Max daily loss kill switch
- ✅ Cooldown period after losses
- ✅ API error fail-safes
- ✅ Spread/liquidity filters
- ✅ No-trade during high latency
- ✅ Demo mode by default

## Monitoring

All trades are logged to `logs/trading.log` with:
- Timestamp and symbol
- Signal reason and Kimi response
- Risk factors applied
- Position size and entry price
- Exit details and PnL

View real-time logs:
```bash
tail -f logs/trading.log
```

## Deployment

### Local Development
```bash
python main.py --mode demo
```

### VPS Deployment
1. Copy project to VPS
2. Install dependencies
3. Configure `.env` with production settings
4. Run with systemd or supervisor:
```bash
sudo systemctl start crypto-scalper
```

## Testing

Run unit tests:
```bash
pytest tests/ -v
```

## Configuration Options

Edit `config/default_config.yaml` to customize:
- Indicator periods
- Risk parameters
- Entry/exit thresholds
- Kimi prompt templates
- API timeouts

## Important Notes

⚠️ **This is a trading system that can lose money.** Always:
- Start with demo mode
- Test thoroughly before using real capital
- Never risk more than you can afford to lose
- Monitor the system regularly
- Understand the strategy before deploying

⚠️ **AI Limitations**: Kimi is used only as a validator. The core strategy is rule-based and deterministic. AI can veto trades but never initiate them.

## License

MIT License - See LICENSE file for details.

## Support

For issues or questions, please refer to the ARCHITECTURE.md document or check the logs for diagnostic information.
