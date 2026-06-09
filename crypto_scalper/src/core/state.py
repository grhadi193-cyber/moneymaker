"""Trading state management."""

from typing import Dict, Optional
from datetime import datetime
from src.utils.logger import get_logger


logger = get_logger(__name__)


class TradingState:
    """
    Centralized state management for the trading system.
    
    Tracks:
    - Current market data
    - Active signals
    - Risk parameters
    - System health
    """
    
    def __init__(self):
        """Initialize trading state."""
        self.is_running = False
        self.last_update = None
        
        # Market state
        self.current_price: float = 0.0
        self.spread_percent: float = 0.0
        self.volume_24h: float = 0.0
        
        # Indicator state
        self.indicators_1m: Optional[Dict] = None
        self.indicators_3m: Optional[Dict] = None
        
        # Signal state
        self.current_signal: Optional[str] = None
        self.signal_reason: str = ""
        self.setup_quality: float = 0.0
        self.kimi_regime: Optional[str] = None
        
        # Risk state
        self.account_equity: float = 0.0
        self.current_drawdown: float = 0.0
        self.consecutive_losses: int = 0
        self.daily_pnl: float = 0.0
        self.daily_trade_count: int = 0
        
        # Position state
        self.has_position: bool = False
        self.position_side: Optional[str] = None
        self.position_size: float = 0.0
        self.entry_price: float = 0.0
        self.unrealized_pnl: float = 0.0
        
        # System health
        self.api_healthy: bool = True
        self.kimi_healthy: bool = True
        self.last_error: Optional[str] = None
        self.error_count: int = 0
        
        # Timing
        self.last_signal_time: Optional[datetime] = None
        self.last_trade_time: Optional[datetime] = None
        self.cooldown_until: Optional[datetime] = None
    
    def update_market_data(
        self,
        price: float,
        spread: float,
        volume_24h: float,
        indicators_1m: Dict,
        indicators_3m: Dict
    ) -> None:
        """Update market data state.
        
        Args:
            price: Current price
            spread: Spread percentage
            volume_24h: 24h volume
            indicators_1m: 1m indicator values
            indicators_3m: 3m indicator values
        """
        self.current_price = price
        self.spread_percent = spread
        self.volume_24h = volume_24h
        self.indicators_1m = indicators_1m
        self.indicators_3m = indicators_3m
        self.last_update = datetime.now()
    
    def update_signal(
        self,
        signal: Optional[str],
        reason: str,
        quality: float,
        kimi_regime: Optional[str]
    ) -> None:
        """Update signal state.
        
        Args:
            signal: LONG, SHORT, or None
            reason: Signal reason
            quality: Setup quality score
            kimi_regime: Kimi's regime classification
        """
        self.current_signal = signal
        self.signal_reason = reason
        self.setup_quality = quality
        self.kimi_regime = kimi_regime
        
        if signal is not None:
            self.last_signal_time = datetime.now()
    
    def update_risk_state(
        self,
        equity: float,
        drawdown: float,
        consecutive_losses: int,
        daily_pnl: float,
        daily_trades: int
    ) -> None:
        """Update risk state.
        
        Args:
            equity: Current equity
            drawdown: Current drawdown
            consecutive_losses: Consecutive loss count
            daily_pnl: Daily PnL
            daily_trades: Daily trade count
        """
        self.account_equity = equity
        self.current_drawdown = drawdown
        self.consecutive_losses = consecutive_losses
        self.daily_pnl = daily_pnl
        self.daily_trade_count = daily_trades
    
    def update_position(
        self,
        has_position: bool,
        side: Optional[str] = None,
        size: float = 0.0,
        entry: float = 0.0,
        unrealized_pnl: float = 0.0
    ) -> None:
        """Update position state.
        
        Args:
            has_position: Whether position is open
            side: Position side (LONG/SHORT)
            size: Position size
            entry: Entry price
            unrealized_pnl: Unrealized PnL
        """
        self.has_position = has_position
        self.position_side = side
        self.position_size = size
        self.entry_price = entry
        self.unrealized_pnl = unrealized_pnl
    
    def record_trade(self) -> None:
        """Record that a trade was executed."""
        self.last_trade_time = datetime.now()
    
    def set_cooldown(self, minutes: int) -> None:
        """Set cooldown period after losses.
        
        Args:
            minutes: Cooldown duration
        """
        from datetime import timedelta
        self.cooldown_until = datetime.now() + timedelta(minutes=minutes)
        logger.info(f"Cooldown set until {self.cooldown_until}")
    
    def is_in_cooldown(self) -> bool:
        """Check if system is in cooldown.
        
        Returns:
            True if in cooldown
        """
        if self.cooldown_until is None:
            return False
        return datetime.now() < self.cooldown_until
    
    def record_error(self, error: str) -> None:
        """Record an error.
        
        Args:
            error: Error message
        """
        self.last_error = error
        self.error_count += 1
        logger.error(f"Error recorded: {error} (count={self.error_count})")
    
    def reset_error_count(self) -> None:
        """Reset error counter."""
        self.error_count = 0
    
    def is_healthy(self) -> bool:
        """Check if system is healthy for trading.
        
        Returns:
            True if healthy
        """
        return (
            self.api_healthy and
            self.error_count < 5 and
            not self.is_in_cooldown()
        )
    
    def get_summary(self) -> Dict:
        """Get state summary.
        
        Returns:
            Dictionary with state information
        """
        return {
            "is_running": self.is_running,
            "current_price": self.current_price,
            "spread": self.spread_percent,
            "signal": self.current_signal,
            "kimi_regime": self.kimi_regime,
            "setup_quality": self.setup_quality,
            "has_position": self.has_position,
            "account_equity": self.account_equity,
            "drawdown": self.current_drawdown,
            "daily_pnl": self.daily_pnl,
            "daily_trades": self.daily_trade_count,
            "consecutive_losses": self.consecutive_losses,
            "api_healthy": self.api_healthy,
            "error_count": self.error_count,
            "in_cooldown": self.is_in_cooldown()
        }
    
    def print_status(self) -> None:
        """Print current status to logger."""
        summary = self.get_summary()
        
        logger.info("=" * 40)
        logger.info("TRADING STATE")
        logger.info("=" * 40)
        logger.info(f"Price: ${summary['current_price']:,.2f}")
        logger.info(f"Spread: {summary['spread']:.3f}%")
        logger.info(f"Signal: {summary['signal'] or 'NONE'}")
        logger.info(f"Kimi: {summary['kimi_regime'] or 'BYPASS'}")
        logger.info(f"Position: {'OPEN' if summary['has_position'] else 'FLAT'}")
        logger.info(f"Equity: ${summary['account_equity']:,.2f}")
        logger.info(f"Daily PnL: ${summary['daily_pnl']:,.2f}")
        logger.info(f"Health: {'OK' if summary['api_healthy'] else 'ERROR'}")
        logger.info("=" * 40)
