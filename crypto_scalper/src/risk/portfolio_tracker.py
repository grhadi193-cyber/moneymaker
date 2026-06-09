"""Portfolio tracking for PnL and drawdown management."""

from typing import Dict, List, Optional
from datetime import datetime, date
from src.utils.logger import get_logger


logger = get_logger(__name__)


class PortfolioTracker:
    """Tracks portfolio state, PnL, and drawdown."""
    
    def __init__(self, initial_equity: float):
        """Initialize portfolio tracker.
        
        Args:
            initial_equity: Starting account equity
        """
        self.initial_equity = initial_equity
        self.current_equity = initial_equity
        self.peak_equity = initial_equity
        
        # Daily tracking
        self.today = date.today()
        self.daily_start_equity = initial_equity
        self.daily_pnl = 0.0
        
        # Trade statistics
        self.total_trades = 0
        self.winning_trades = 0
        self.losing_trades = 0
        self.consecutive_losses = 0
        self.consecutive_wins = 0
        
        # Trade history
        self.trades: List[Dict] = []
        
        # Daily trade count
        self.daily_trade_count = 0
    
    def update_equity(self, new_equity: float) -> None:
        """Update current equity.
        
        Args:
            new_equity: New equity value
        """
        self.current_equity = new_equity
        
        # Update peak
        if new_equity > self.peak_equity:
            self.peak_equity = new_equity
        
        # Check for new day
        current_date = date.today()
        if current_date != self.today:
            self._reset_daily(current_date)
    
    def _reset_daily(self, new_date: date) -> None:
        """Reset daily counters for new trading day.
        
        Args:
            new_date: New trading date
        """
        logger.info(f"New trading day: {new_date}")
        self.today = new_date
        self.daily_start_equity = self.current_equity
        self.daily_pnl = 0.0
        self.daily_trade_count = 0
    
    def record_trade(
        self,
        symbol: str,
        side: str,
        entry_price: float,
        exit_price: float,
        position_size: float,
        pnl: float,
        exit_reason: str
    ) -> None:
        """Record a completed trade.
        
        Args:
            symbol: Trading pair
            side: LONG or SHORT
            entry_price: Entry price
            exit_price: Exit price
            position_size: Position size
            pnl: Profit/loss
            exit_reason: Reason for exit
        """
        trade_record = {
            "timestamp": datetime.now(),
            "symbol": symbol,
            "side": side,
            "entry_price": entry_price,
            "exit_price": exit_price,
            "position_size": position_size,
            "pnl": pnl,
            "exit_reason": exit_reason
        }
        
        self.trades.append(trade_record)
        self.total_trades += 1
        self.daily_trade_count += 1
        self.daily_pnl += pnl
        
        # Update win/loss stats
        if pnl > 0:
            self.winning_trades += 1
            self.consecutive_wins += 1
            self.consecutive_losses = 0
        elif pnl < 0:
            self.losing_trades += 1
            self.consecutive_losses += 1
            self.consecutive_wins = 0
        else:
            # Breakeven - reset both
            self.consecutive_losses = 0
            self.consecutive_wins = 0
        
        # Update equity
        self.update_equity(self.current_equity + pnl)
        
        logger.info(
            f"Trade recorded: {symbol} {side}, PnL=${pnl:.2f}, "
            f"consecutive_losses={self.consecutive_losses}"
        )
    
    def get_current_drawdown(self) -> float:
        """Calculate current drawdown from peak.
        
        Returns:
            Drawdown as decimal (e.g., 0.05 for 5%)
        """
        if self.peak_equity == 0:
            return 0.0
        
        drawdown = (self.peak_equity - self.current_equity) / self.peak_equity
        return max(0.0, drawdown)
    
    def get_daily_drawdown(self) -> float:
        """Calculate drawdown from start of day.
        
        Returns:
            Daily drawdown as decimal
        """
        if self.daily_start_equity == 0:
            return 0.0
        
        drawdown = (self.daily_start_equity - self.current_equity) / self.daily_start_equity
        return max(0.0, drawdown)
    
    def get_daily_return(self) -> float:
        """Calculate daily return percentage.
        
        Returns:
            Daily return as decimal
        """
        if self.daily_start_equity == 0:
            return 0.0
        
        return (self.current_equity - self.daily_start_equity) / self.daily_start_equity
    
    def get_consecutive_losses(self) -> int:
        """Get current consecutive loss count.
        
        Returns:
            Number of consecutive losses
        """
        return self.consecutive_losses
    
    def get_daily_trade_count(self) -> int:
        """Get number of trades today.
        
        Returns:
            Trade count
        """
        return self.daily_trade_count
    
    def get_win_rate(self) -> float:
        """Calculate win rate.
        
        Returns:
            Win rate as decimal (0.0 to 1.0)
        """
        if self.total_trades == 0:
            return 0.0
        
        return self.winning_trades / self.total_trades
    
    def get_profit_factor(self) -> float:
        """Calculate profit factor (gross profit / gross loss).
        
        Returns:
            Profit factor
        """
        gross_profit = sum(t["pnl"] for t in self.trades if t["pnl"] > 0)
        gross_loss = abs(sum(t["pnl"] for t in self.trades if t["pnl"] < 0))
        
        if gross_loss == 0:
            return float('inf') if gross_profit > 0 else 0.0
        
        return gross_profit / gross_loss
    
    def get_portfolio_summary(self) -> Dict:
        """Get comprehensive portfolio summary.
        
        Returns:
            Dictionary with portfolio statistics
        """
        return {
            "initial_equity": self.initial_equity,
            "current_equity": self.current_equity,
            "peak_equity": self.peak_equity,
            "total_pnl": self.current_equity - self.initial_equity,
            "total_pnl_percent": (self.current_equity - self.initial_equity) / self.initial_equity,
            "current_drawdown": self.get_current_drawdown(),
            "daily_pnl": self.daily_pnl,
            "daily_return": self.get_daily_return(),
            "daily_trade_count": self.daily_trade_count,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": self.get_win_rate(),
            "profit_factor": self.get_profit_factor(),
            "consecutive_losses": self.consecutive_losses,
            "consecutive_wins": self.consecutive_wins
        }
    
    def print_summary(self) -> None:
        """Print portfolio summary to logger."""
        summary = self.get_portfolio_summary()
        
        logger.info("=" * 50)
        logger.info("PORTFOLIO SUMMARY")
        logger.info("=" * 50)
        logger.info(f"Equity: ${summary['current_equity']:,.2f} "
                   f"(Peak: ${summary['peak_equity']:,.2f})")
        logger.info(f"Total PnL: ${summary['total_pnl']:,.2f} "
                   f"({summary['total_pnl_percent']:.2%})")
        logger.info(f"Current Drawdown: {summary['current_drawdown']:.2%}")
        logger.info(f"Daily PnL: ${summary['daily_pnl']:,.2f} "
                   f"({summary['daily_return']:.2%})")
        logger.info(f"Trades Today: {summary['daily_trade_count']}")
        logger.info(f"Total Trades: {summary['total_trades']} "
                   f"(Win Rate: {summary['win_rate']:.1%})")
        logger.info(f"Profit Factor: {summary['profit_factor']:.2f}")
        logger.info(f"Consecutive Losses: {summary['consecutive_losses']}")
        logger.info("=" * 50)
