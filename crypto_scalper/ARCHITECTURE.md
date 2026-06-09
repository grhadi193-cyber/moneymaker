# Crypto Scalping System - Architecture Document

## A. Architecture Overview

### System Design Philosophy
This is a **production-grade modular trading system** designed for fast scalping on crypto futures. The architecture follows these principles:

1. **Separation of Concerns**: Each module has a single responsibility
2. **Deterministic Execution**: All trading logic is rule-based and reproducible
3. **Anti-Fragile Risk Management**: Position sizing adapts to market conditions
4. **AI-Augmented Decision Making**: Kimi K2.6 acts as a regime validator, not a trigger
5. **Observability First**: Every decision is logged with full context

### High-Level Components

```
┌─────────────────────────────────────────────────────────────────┐
│                        LIVE TRADING LOOP                         │
├─────────────────────────────────────────────────────────────────┤
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │ Data Module  │→ │Strategy Module│→ │ Risk Engine  │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
│         ↓                  ↓                  ↓                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │Market Data   │  │ Kimi Gate    │  │Position Size │          │
│  │(1m/3m OHLCV) │  │(Regime Check)│  │(Dynamic)     │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
│         ↓                  ↓                  ↓                 │
│  ┌──────────────────────────────────────────────────┐           │
│  │              Execution Module (WEEX)             │           │
│  └──────────────────────────────────────────────────┘           │
│         ↓                                                         │
│  ┌──────────────────────────────────────────────────┐           │
│  │           Observability & Logging Layer          │           │
│  └──────────────────────────────────────────────────┘           │
└─────────────────────────────────────────────────────────────────┘
```

## B. Data Flow

### Ingestion Pipeline
1. **Market Data Fetcher** polls WEEX API every 1m/3m for OHLCV
2. Data is normalized into pandas DataFrame with timestamp index
3. Technical indicators are computed on-the-fly (EMA, RSI, ATR, Volume MA)
4. Market state is cached in memory for low-latency access

### Decision Pipeline
```
Raw OHLCV → Indicator Calculation → Signal Generation → Kimi Validation → Risk Sizing → Order Execution
```

### Step-by-Step Flow
1. **Fetch Candles**: Get latest 100 candles for context + latest closed candle
2. **Compute Indicators**:
   - EMA(9), EMA(21) for trend
   - RSI(7) for overbought/oversold
   - ATR(14) for volatility
   - Volume MA(20) for liquidity check
3. **Generate Raw Signal**: Long/Short/NoTrade based on strategy rules
4. **Kimi Gate**: Send market summary → Receive regime classification
5. **Risk Engine**: Calculate position size based on:
   - Account equity
   - ATR-based stop distance
   - Volatility regime factor
   - Current drawdown
   - Setup quality score
   - Consecutive loss count
6. **Execute Order**: Submit to WEEX demo with proper signing
7. **Monitor Position**: Track PnL, update trailing stops if applicable
8. **Log Everything**: Trade journal with full context

## C. Risk Model - Floating Position Sizing

### Core Formula
```
Position Size = (Account Equity × Base Risk % × Volatility Factor × Drawdown Factor × Setup Quality) / Stop Distance
```

### Components

#### 1. Base Risk Per Trade
- Default: 1% of account equity
- Configurable per strategy profile

#### 2. ATR-Based Stop Distance
```
Stop Distance (in price) = ATR(14) × Multiplier (default 1.5)
Stop Distance (in %) = Stop Distance / Entry Price
```

#### 3. Volatility Regime Factor
- Low Vol (ATR < 0.5%): Factor = 1.2 (increase size)
- Normal Vol (0.5% ≤ ATR ≤ 2%): Factor = 1.0
- High Vol (ATR > 2%): Factor = 0.5 (reduce size)

#### 4. Drawdown Throttle
- Drawdown < 5%: Factor = 1.0
- 5% ≤ Drawdown < 10%: Factor = 0.7
- 10% ≤ Drawdown < 15%: Factor = 0.4
- Drawdown ≥ 15%: Factor = 0.0 (halt trading)

#### 5. Setup Quality Multiplier
- Scored 0.5 to 1.5 based on:
  - Trend alignment strength
  - RSI extreme level
  - Volume confirmation
  - Spread tightness

#### 6. Daily Loss Kill Switch
- Max daily loss: 3% of starting equity
- If breached: halt all trading until next day

#### 7. Consecutive Loss Throttle
- 0 losses: Factor = 1.0
- 1-2 losses: Factor = 0.8
- 3-4 losses: Factor = 0.5
- 5+ losses: Factor = 0.0 (cool-down required)

### Anti-Fragile Properties
- Reduces exposure during adverse conditions
- Increases exposure only when edge is strong
- Hard limits prevent catastrophic loss
- Adaptive to changing market regimes

## D. Strategy Logic - Scalping Engine

### Timeframes
- **Primary**: 1-minute for entry timing
- **Context**: 3-minute for trend confirmation

### Entry Conditions (LONG example)

#### Must-Have Conditions
1. **Trend Filter**: EMA(9) > EMA(21) on 3m
2. **RSI Trigger**: RSI(7) < 30 (oversold) on 1m
3. **Volume Confirmation**: Current volume > 1.5 × Volume MA(20)
4. **Spread Filter**: Bid-Ask spread < 0.05%
5. **Liquidity Filter**: 24h volume > $10M

#### No-Trade Conditions
- Spread > 0.1%
- Volume < 0.5 × average
- During major news events (configurable blackout times)
- API latency > 500ms
- Already at max daily trades

### Exit Conditions
1. **Hard Stop Loss**: Entry ± (ATR × 1.5)
2. **Take Profit**: Entry ± (ATR × 2.0)
3. **Time Exit**: Close after 15 minutes if neither hit
4. **Trailing Stop**: Move stop to breakeven after 1R profit

### Short Entries
Mirror logic for shorts:
- EMA(9) < EMA(21)
- RSI(7) > 70
- Same volume/spread filters

## E. Project Tree

```
crypto_scalper/
├── ARCHITECTURE.md           # This document
├── README.md                 # Setup and usage instructions
├── requirements.txt          # Python dependencies
├── .env.example              # Environment variable template
├── config/
│   ├── __init__.py
│   ├── settings.py           # Main configuration loader
│   └── default_config.yaml   # Default strategy parameters
├── src/
│   ├── __init__.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── event_loop.py     # Main async loop coordinator
│   │   └── state.py          # Shared state management
│   ├── data/
│   │   ├── __init__.py
│   │   ├── market_data.py    # OHLCV fetcher and cache
│   │   └── indicators.py     # Technical indicator calculations
│   ├── strategy/
│   │   ├── __init__.py
│   │   ├── signal_engine.py  # Entry/exit signal generation
│   │   └── kimig_gate.py     # Kimi AI regime classifier
│   ├── risk/
│   │   ├── __init__.py
│   │   ├── risk_engine.py    # Floating position sizing
│   │   └── portfolio_tracker.py # PnL and drawdown tracking
│   ├── execution/
│   │   ├── __init__.py
│   │   ├── weex_client.py    # WEEX API client with auth
│   │   └── order_manager.py  # Order lifecycle management
│   └── utils/
│       ├── __init__.py
│       ├── logger.py         # Structured logging setup
│       ├── helpers.py        # Utility functions
│       └── backtest.py       # Walk-forward backtesting
├── tests/
│   ├── __init__.py
│   ├── test_risk_engine.py
│   ├── test_strategy.py
│   └── test_weex_client.py
├── logs/
│   └── .gitkeep
├── main.py                   # Entry point for live trading
├── backtest.py               # Entry point for backtesting
└── run_demo.sh               # Convenience script for demo mode
```

## Key Design Decisions

1. **Kimi as Validator Only**: AI can veto a trade but never initiate one. This prevents hallucination-driven losses.

2. **Deterministic Core**: All entry/exit rules are explicit mathematical conditions. No ML black boxes in the critical path.

3. **Floating Risk**: Position size is recalculated every trade based on current market regime and account health.

4. **Demo-First Approach**: System runs on WEEX sim environment by default. Mainnet requires explicit config change.

5. **Modular Testing**: Each component can be unit-tested in isolation. Backtester uses same strategy code as live system.

6. **Observability**: Every trade logged with:
   - Timestamp
   - Signal reason
   - Kimi response
   - Risk factors applied
   - Final position size
   - Execution details

7. **Safety First**: Multiple layers of protection against overtrading, excessive loss, and API failures.

## Assumptions Made

1. **WEEX API Structure**: Based on standard REST patterns for crypto exchanges. Actual endpoints may need adjustment.

2. **Kimi API Compatibility**: Assuming NVIDIA endpoint accepts OpenAI-style JSON payloads.

3. **Latency Requirements**: For 1m scalping, round-trip API latency must be <200ms for reliable fills.

4. **Capital Efficiency**: Minimum account size of $1000 recommended for meaningful position sizes after fees.

5. **Fee Structure**: Assuming maker/taker fees of 0.02%/0.05% for backtesting slippage models.

6. **Data Quality**: Assuming WEEX provides accurate, non-manipulated OHLCV data suitable for technical analysis.
