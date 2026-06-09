#!/usr/bin/env python3
"""
Backtesting entry point for the crypto scalping system.

Usage:
    python backtest.py --data data/btcusdt_1m.csv --symbol BTCUSDT
"""

import argparse
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

import pandas as pd
from config import load_config
from src.utils.logger import setup_logger
from src.data.indicators import IndicatorCalculator
from src.strategy.signal_engine import SignalEngine
from src.risk.risk_engine import RiskEngine
from src.utils.backtest import Backtester


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Crypto Scalping System - Backtester"
    )

    parser.add_argument(
        "--data",
        type=str,
        required=True,
        help="Path to CSV file with OHLCV data"
    )

    parser.add_argument(
        "--symbol",
        type=str,
        default="BTCUSDT",
        help="Trading pair symbol"
    )

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to custom config file"
    )

    parser.add_argument(
        "--initial-equity",
        type=float,
        default=10000.0,
        help="Initial account equity for backtest"
    )

    parser.add_argument(
        "--windows",
        type=int,
        default=5,
        help="Number of walk-forward windows"
    )

    parser.add_argument(
        "--output",
        type=str,
        default="backtest_results.csv",
        help="Output file for trade log"
    )

    return parser.parse_args()


def main():
    """Main backtesting entry point."""
    args = parse_args()

    # Load configuration
    config = load_config(args.config)

    # Setup logging
    log_config = config.get_logging_config()
    logger = setup_logger(
        name="crypto_scalper_backtest",
        log_file="logs/backtest.log",
        level=log_config["level"],
        format_str=log_config["format"]
    )

    logger.info("=" * 60)
    logger.info("CRYPTO SCALPING SYSTEM - BACKTEST")
    logger.info("=" * 60)

    # Load data
    logger.info(f"Loading data from {args.data}")
    try:
        df = pd.read_csv(args.data, parse_dates=['timestamp'], index_col='timestamp')
    except Exception as e:
        # Try without timestamp column
        df = pd.read_csv(args.data)
        if 'timestamp' not in df.columns and df.columns[0] in ['time', 'date', 'datetime']:
            df['timestamp'] = pd.to_datetime(df[df.columns[0]])
            df.set_index('timestamp', inplace=True)
        else:
            logger.error(f"Could not load data: {e}")
            sys.exit(1)

    logger.info(f"Loaded {len(df)} candles")
    logger.info(f"Date range: {df.index.min()} to {df.index.max()}")

    # Validate data has required columns
    required_cols = ['open', 'high', 'low', 'close', 'volume']
    missing_cols = [col for col in required_cols if col.lower() not in [c.lower() for c in df.columns]]
    if missing_cols:
        logger.error(f"Missing required columns: {missing_cols}")
        sys.exit(1)

    # Normalize column names to lowercase
    df.columns = [c.lower() for c in df.columns]

    # Initialize components
    logger.info("Initializing backtest components...")

    indicator_calc = IndicatorCalculator()
    
    signal_engine = SignalEngine(
        indicator_config=config.get_indicator_config(),
        filter_config=config.get_filter_config()
    )

    risk_engine = RiskEngine(config.get_risk_config())

    backtester = Backtester(
        initial_equity=args.initial_equity,
        maker_fee=config.get("backtest", "maker_fee", default=0.0002),
        taker_fee=config.get("backtest", "taker_fee", default=0.0005),
        slippage_bps=config.get("backtest", "slippage_bps", default=2.0),
        leverage=config.get("trading", "leverage", default=10),
    )

    # Run backtest
    logger.info("Running walk-forward backtest...")
    result = backtester.run(
        data=df,
        signal_engine=signal_engine,
        risk_engine=risk_engine,
        indicator_calc=indicator_calc,
        walk_forward_windows=args.windows,
    )

    # Export results
    backtester.export_trades(result.trades, args.output)
    logger.info(f"Trade log exported to {args.output}")

    # Print summary
    print("\n" + "=" * 60)
    print("BACKTEST SUMMARY")
    print("=" * 60)
    print(f"Total Trades:          {result.total_trades}")
    print(f"Winning Trades:        {result.winning_trades} ({result.win_rate:.2%})")
    print(f"Losing Trades:         {result.losing_trades}")
    print(f"Net PnL:               ${result.net_pnl:.2f} ({result.net_pnl / args.initial_equity:.2%})")
    print(f"Total Fees:            ${result.total_fees:.2f}")
    print(f"Total Slippage:        ${result.total_slippage:.2f}")
    print(f"Max Drawdown:          {result.max_drawdown:.2%}")
    print(f"Sharpe Ratio:          {result.sharpe_ratio:.2f}")
    print(f"Profit Factor:         {result.profit_factor:.2f}")
    print(f"Avg Trade PnL:         ${result.avg_trade_pnl:.2f}")
    print(f"Avg Winner:            ${result.avg_winner:.2f}")
    print(f"Avg Loser:             ${result.avg_loser:.2f}")
    print(f"Largest Winner:        ${result.largest_winner:.2f}")
    print(f"Largest Loser:         ${result.largest_loser:.2f}")
    print(f"Avg Holding Time:      {result.avg_holding_time_minutes:.1f} minutes")
    print("=" * 60)

    # Save equity curve
    equity_df = pd.DataFrame({
        'equity': result.equity_curve.values,
        'drawdown': (result.equity_curve - result.equity_curve.expanding(min_periods=1).max()) / result.equity_curve.expanding(min_periods=1).max()
    })
    equity_df.to_csv("equity_curve.csv", index=False)
    logger.info("Equity curve saved to equity_curve.csv")

    return 0 if result.net_pnl > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
