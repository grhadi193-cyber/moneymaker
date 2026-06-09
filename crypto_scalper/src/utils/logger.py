"""Structured logging setup for the trading system."""

import logging
import sys
from pathlib import Path
from typing import Optional
from logging.handlers import RotatingFileHandler


def setup_logger(
    name: str,
    log_file: Optional[str] = None,
    level: str = "INFO",
    format_str: Optional[str] = None
) -> logging.Logger:
    """Set up a logger with console and file handlers.
    
    Args:
        name: Logger name (usually __name__)
        log_file: Path to log file. If None, only console output.
        level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        format_str: Custom format string. Uses default if not provided.
        
    Returns:
        Configured logger instance
    """
    if format_str is None:
        format_str = "%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s"
    
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper()))
    
    # Clear existing handlers
    logger.handlers.clear()
    
    # Create formatter
    formatter = logging.Formatter(format_str)
    formatter.default_time_msec = 0
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.setLevel(getattr(logging, level.upper()))
    logger.addHandler(console_handler)
    
    # File handler with rotation
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=10*1024*1024,  # 10 MB
            backupCount=5,
            encoding='utf-8'
        )
        file_handler.setFormatter(formatter)
        file_handler.setLevel(getattr(logging, level.upper()))
        logger.addHandler(file_handler)
    
    return logger


def get_logger(name: str) -> logging.Logger:
    """Get an existing logger by name.
    
    Args:
        name: Logger name
        
    Returns:
        Logger instance
    """
    return logging.getLogger(name)


class TradeLogger:
    """Specialized logger for trade journal entries."""
    
    def __init__(self, base_logger: logging.Logger, journal_file: str):
        """Initialize trade logger.
        
        Args:
            base_logger: Base logger instance
            journal_file: Path to CSV journal file
        """
        self.logger = base_logger
        self.journal_file = Path(journal_file)
        self._initialize_journal()
    
    def _initialize_journal(self) -> None:
        """Initialize journal CSV file with headers."""
        if not self.journal_file.exists():
            self.journal_file.parent.mkdir(parents=True, exist_ok=True)
            headers = [
                "timestamp", "symbol", "side", "entry_price", "exit_price",
                "position_size", "pnl", "pnl_percent", "setup_quality",
                "kimi_regime", "risk_factors", "exit_reason", "notes"
            ]
            with open(self.journal_file, 'w') as f:
                f.write(",".join(headers) + "\n")
    
    def log_trade(
        self,
        timestamp: str,
        symbol: str,
        side: str,
        entry_price: float,
        exit_price: Optional[float],
        position_size: float,
        pnl: Optional[float],
        pnl_percent: Optional[float],
        setup_quality: float,
        kimi_regime: str,
        risk_factors: dict,
        exit_reason: Optional[str],
        notes: str = ""
    ) -> None:
        """Log a trade to the journal.
        
        Args:
            timestamp: Trade timestamp
            symbol: Trading pair
            side: LONG or SHORT
            entry_price: Entry price
            exit_price: Exit price (None if still open)
            position_size: Position size in base currency
            pnl: Profit/loss in quote currency
            pnl_percent: Profit/loss percentage
            setup_quality: Setup quality score (0.5-1.5)
            kimi_regime: Kimi's regime classification
            risk_factors: Dict of risk factors applied
            exit_reason: Reason for exit
            notes: Additional notes
        """
        # Log to main logger
        self.logger.info(
            f"TRADE: {symbol} {side} @ {entry_price}, "
            f"size={position_size}, quality={setup_quality}, "
            f"kimi={kimi_regime}"
        )
        
        # Append to CSV journal
        with open(self.journal_file, 'a') as f:
            row = [
                timestamp, symbol, side, str(entry_price),
                str(exit_price) if exit_price else "",
                str(position_size),
                str(pnl) if pnl is not None else "",
                str(pnl_percent) if pnl_percent is not None else "",
                str(setup_quality), kimi_regime,
                str(risk_factors), exit_reason or "", notes
            ]
            f.write(",".join(row) + "\n")
