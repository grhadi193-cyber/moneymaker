#!/usr/bin/env python3
"""
Main entry point for the crypto scalping system.

Usage:
    python main.py --mode demo --symbol BTCUSDT --duration 60
    python main.py --mode mainnet --symbol ETHUSDT
"""

import argparse
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from config import load_config
from src.utils.logger import setup_logger, TradeLogger
from src.data.market_data import MarketDataFetcher
from src.data.indicators import IndicatorCalculator
from src.strategy.signal_engine import SignalEngine
from src.strategy.kimi_gate import KimiGate
from src.risk.risk_engine import RiskEngine
from src.risk.portfolio_tracker import PortfolioTracker
from src.execution.weex_client import WeexClient
from src.execution.order_manager import OrderManager
from src.core.event_loop import TradingLoop


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Crypto Scalping System"
    )
    
    parser.add_argument(
        "--mode",
        type=str,
        default="demo",
        choices=["demo", "mainnet"],
        help="Trading mode (demo or mainnet)"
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
        "--duration",
        type=int,
        default=None,
        help="Run duration in minutes (None for indefinite)"
    )
    
    parser.add_argument(
        "--initial-equity",
        type=float,
        default=10000.0,
        help="Initial account equity for tracking"
    )
    
    return parser.parse_args()


def main():
    """Main entry point."""
    args = parse_args()
    
    # Load configuration
    config = load_config(args.config)
    
    # Override with CLI args
    config._config["trading"]["mode"] = args.mode
    config._config["trading"]["symbol"] = args.symbol
    
    # Setup logging
    log_config = config.get_logging_config()
    base_logger = setup_logger(
        name="crypto_scalper",
        log_file=log_config["file"],
        level=log_config["level"],
        format_str=log_config["format"]
    )
    
    base_logger.info("=" * 60)
    base_logger.info("CRYPTO SCALPING SYSTEM STARTING")
    base_logger.info("=" * 60)
    base_logger.info(f"Mode: {args.mode}")
    base_logger.info(f"Symbol: {args.symbol}")
    base_logger.info(f"Duration: {args.duration or 'indefinite'} minutes")
    
    # Initialize components
    base_logger.info("Initializing components...")
    
    # WEEX Client
    weex_creds = config.get_weex_credentials()
    weex_client = WeexClient(
        base_url=config.get_weex_base_url(),
        api_key=weex_creds["api_key"],
        api_secret=weex_creds["api_secret"],
        api_passphrase=weex_creds["api_passphrase"],
        timeout=config.get("weex", "timeout_seconds", default=10),
        max_retries=config.get("weex", "max_retries", default=3)
    )
    
    # Test connection
    if not weex_client.health_check():
        base_logger.error("WEEX API health check failed!")
        sys.exit(1)
    
    base_logger.info("WEEX API connected")
    
    # Market data fetcher
    fetcher = MarketDataFetcher(
        base_url=config.get_weex_base_url(),
        api_key=weex_creds["api_key"],
        api_secret=weex_creds["api_secret"],
        api_passphrase=weex_creds["api_passphrase"]
    )
    
    # Indicator calculator
    indicator_calc = IndicatorCalculator()
    
    # Strategy components
    signal_engine = SignalEngine(
        indicator_config=config.get_indicator_config(),
        filter_config=config.get_filter_config()
    )
    
    kimi_config = config.get_kimi_config()
    kimi_gate = KimiGate(kimi_config)
    
    if kimi_gate.enabled:
        base_logger.info("Kimi gate enabled")
    else:
        base_logger.warning("Kimi gate disabled")
    
    # Risk management
    risk_engine = RiskEngine(config.get_risk_config())
    portfolio = PortfolioTracker(initial_equity=args.initial_equity)
    
    # Order management
    order_manager = OrderManager(
        weex_client=weex_client,
        symbol=args.symbol,
        leverage=config.get("trading", "leverage", default=10),
        exit_config=config.get_exit_config()
    )
    
    # Trade logger
    trade_logger = TradeLogger(
        base_logger=base_logger,
        journal_file=log_config.get("trade_journal_file", "logs/trade_journal.csv")
    )
    
    # Create trading loop
    trading_loop = TradingLoop(
        config=config,
        market_fetcher=fetcher,
        indicator_calc=indicator_calc,
        signal_engine=signal_engine,
        kimi_gate=kimi_gate,
        risk_engine=risk_engine,
        portfolio_tracker=portfolio,
        order_manager=order_manager,
        trade_logger=trade_logger
    )
    
    base_logger.info("All components initialized")
    base_logger.info("Starting trading loop...")
    
    try:
        # Run the trading loop
        trading_loop.run(duration_minutes=args.duration)
        
    except KeyboardInterrupt:
        base_logger.info("Shutdown requested by user")
    except Exception as e:
        base_logger.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)
    finally:
        base_logger.info("System shutdown complete")


if __name__ == "__main__":
    main()
