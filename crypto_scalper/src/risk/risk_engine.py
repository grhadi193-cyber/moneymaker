"""Floating position sizing risk engine."""

import numpy as np
from typing import Dict, Optional, Tuple
from src.utils.logger import get_logger


logger = get_logger(__name__)


class RiskEngine:
    """
    Floating position sizing engine with adaptive risk management.
    
    Position Size = (Equity × Base Risk × Vol Factor × DD Factor × Quality) / Stop Distance
    """
    
    def __init__(self, config: Dict):
        """Initialize risk engine.
        
        Args:
            config: Risk configuration dictionary
        """
        self.config = config
        self.base_risk = config["base_risk_percent"] / 100.0
        self.max_daily_loss = config["max_daily_loss_percent"] / 100.0
        
        # Volatility regime thresholds
        vol_config = config["volatility_regime"]
        self.vol_low_thresh = vol_config["low_threshold"]
        self.vol_high_thresh = vol_config["high_threshold"]
        self.vol_low_factor = vol_config["low_factor"]
        self.vol_normal_factor = vol_config["normal_factor"]
        self.vol_high_factor = vol_config["high_factor"]
        
        # Drawdown throttle levels
        dd_config = config["drawdown_throttle"]
        self.dd_levels = [
            (dd_config["level_1"], dd_config["factor_1"]),
            (dd_config["level_2"], dd_config["factor_2"]),
            (dd_config["level_3"], dd_config["factor_3"]),
        ]
        self.dd_halt_level = dd_config["halt_level"]
        
        # Consecutive loss factors
        cl_config = config["consecutive_loss"]
        self.cl_factors = {
            0: 1.0,
            1: cl_config["loss_1_2_factor"],
            2: cl_config["loss_1_2_factor"],
            3: cl_config["loss_3_4_factor"],
            4: cl_config["loss_3_4_factor"],
            5: cl_config["loss_5_plus_factor"],
        }
        
        # Setup quality bounds
        sq_config = config["setup_quality"]
        self.min_quality = sq_config["min_score"]
        self.max_quality = sq_config["max_score"]
    
    def calculate_volatility_factor(self, atr_percent: float) -> float:
        """Calculate volatility regime factor.
        
        Args:
            atr_percent: ATR as percentage of price
            
        Returns:
            Volatility factor (0.5 to 1.2)
        """
        if atr_percent < self.vol_low_thresh:
            return self.vol_low_factor
        elif atr_percent > self.vol_high_thresh:
            return self.vol_high_factor
        else:
            return self.vol_normal_factor
    
    def calculate_drawdown_factor(self, current_dd: float) -> float:
        """Calculate drawdown throttle factor.
        
        Args:
            current_dd: Current drawdown as decimal (e.g., 0.05 for 5%)
            
        Returns:
            Drawdown factor (0.0 to 1.0)
        """
        if current_dd >= self.dd_halt_level:
            return 0.0
        
        for level, factor in self.dd_levels:
            if current_dd < level:
                return factor
        
        return 0.0
    
    def calculate_consecutive_loss_factor(self, consecutive_losses: int) -> float:
        """Calculate consecutive loss throttle factor.
        
        Args:
            consecutive_losses: Number of consecutive losses
            
        Returns:
            Loss factor (0.0 to 1.0)
        """
        # Cap at 5+ losses
        key = min(consecutive_losses, 5)
        return self.cl_factors.get(key, 0.0)
    
    def calculate_setup_quality(
        self,
        trend_strength: float,
        rsi_extreme: float,
        volume_ratio: float,
        spread_percent: float
    ) -> float:
        """Calculate setup quality multiplier.
        
        Args:
            trend_strength: EMA divergence strength (0.0 to 1.0)
            rsi_extreme: RSI extremeness (0.0 to 1.0, higher = more extreme)
            volume_ratio: Current volume / average volume
            spread_percent: Bid-ask spread percentage
            
        Returns:
            Quality score (0.5 to 1.5)
        """
        base_score = 1.0
        
        # Trend alignment bonus (up to +0.2)
        trend_bonus = min(trend_strength * 0.2, 0.2)
        
        # RSI extreme bonus (up to +0.2)
        rsi_bonus = min(rsi_extreme * 0.2, 0.2)
        
        # Volume confirmation bonus (up to +0.1)
        if volume_ratio > 1.5:
            volume_bonus = 0.1
        elif volume_ratio > 1.0:
            volume_bonus = 0.05
        else:
            volume_bonus = -0.1
        
        # Spread penalty (up to -0.2)
        if spread_percent < 0.02:
            spread_penalty = 0.0
        elif spread_percent < 0.05:
            spread_penalty = -0.05
        else:
            spread_penalty = -0.2
        
        quality = base_score + trend_bonus + rsi_bonus + volume_bonus + spread_penalty
        
        # Clamp to bounds
        return max(self.min_quality, min(self.max_quality, quality))
    
    def calculate_position_size(
        self,
        account_equity: float,
        entry_price: float,
        atr: float,
        atr_percent: float,
        current_drawdown: float,
        consecutive_losses: int,
        setup_quality: float,
        leverage: int = 1
    ) -> Tuple[float, float, Dict]:
        """
        Calculate optimal position size with all risk factors.
        
        Args:
            account_equity: Current account equity in quote currency
            entry_price: Planned entry price
            atr: Average True Range value
            atr_percent: ATR as percentage of price
            current_drawdown: Current portfolio drawdown (decimal)
            consecutive_losses: Number of consecutive losses
            setup_quality: Setup quality score (0.5-1.5)
            leverage: Leverage multiplier
            
        Returns:
            Tuple of (position_size, stop_distance, risk_factors_dict)
        """
        # Calculate individual factors
        vol_factor = self.calculate_volatility_factor(atr_percent)
        dd_factor = self.calculate_drawdown_factor(current_drawdown)
        cl_factor = self.calculate_consecutive_loss_factor(consecutive_losses)
        
        # Combined risk multiplier
        total_multiplier = vol_factor * dd_factor * cl_factor * setup_quality
        
        # Check if trading should be halted
        if dd_factor == 0.0 or cl_factor == 0.0:
            logger.warning(
                f"Trading halted: DD factor={dd_factor}, CL factor={cl_factor}"
            )
            return 0.0, 0.0, {
                "vol_factor": vol_factor,
                "dd_factor": dd_factor,
                "cl_factor": cl_factor,
                "quality": setup_quality,
                "total_multiplier": 0.0,
                "halted": True,
                "halt_reason": "drawdown_limit" if dd_factor == 0.0 else "consecutive_losses"
            }
        
        # Calculate stop distance (ATR-based)
        atr_multiplier = self.config.get("atr_multiplier_sl", 1.5)
        stop_distance = atr * atr_multiplier
        stop_distance_pct = stop_distance / entry_price
        
        # Calculate risk amount
        risk_amount = account_equity * self.base_risk * total_multiplier
        
        # Calculate position size
        # Position Size = Risk Amount / Stop Distance %
        if stop_distance_pct == 0:
            position_size = 0.0
        else:
            position_size = risk_amount / stop_distance_pct
        
        # Apply leverage
        position_size *= leverage
        
        risk_factors = {
            "vol_factor": vol_factor,
            "dd_factor": dd_factor,
            "cl_factor": cl_factor,
            "quality": setup_quality,
            "total_multiplier": total_multiplier,
            "stop_distance": stop_distance,
            "stop_distance_pct": stop_distance_pct,
            "risk_amount": risk_amount,
            "halted": False
        }
        
        logger.info(
            f"Position size calculated: {position_size:.4f} "
            f"(risk=${risk_amount:.2f}, stop={stop_distance_pct:.2%})"
        )
        
        return position_size, stop_distance, risk_factors
    
    def check_daily_loss_limit(
        self,
        daily_pnl: float,
        starting_equity: float
    ) -> bool:
        """Check if daily loss limit has been breached.
        
        Args:
            daily_pnl: Total PnL for the day
            starting_equity: Equity at start of day
            
        Returns:
            True if trading should continue, False if halted
        """
        daily_loss_pct = abs(daily_pnl) / starting_equity if daily_pnl < 0 else 0
        
        if daily_pnl < 0 and daily_loss_pct >= self.max_daily_loss:
            logger.error(
                f"Daily loss limit breached: {daily_loss_pct:.2%} >= {self.max_daily_loss:.2%}"
            )
            return False
        
        return True
    
    def get_risk_summary(
        self,
        account_equity: float,
        atr_percent: float,
        current_dd: float,
        consecutive_losses: int
    ) -> str:
        """Get human-readable risk summary.
        
        Args:
            account_equity: Current equity
            atr_percent: ATR percentage
            current_dd: Current drawdown
            consecutive_losses: Consecutive loss count
            
        Returns:
            Formatted risk summary string
        """
        vol_factor = self.calculate_volatility_factor(atr_percent)
        dd_factor = self.calculate_drawdown_factor(current_dd)
        cl_factor = self.calculate_consecutive_loss_factor(consecutive_losses)
        
        summary = (
            f"Risk Summary:\n"
            f"  Account Equity: ${account_equity:,.2f}\n"
            f"  Base Risk: {self.base_risk:.1%}\n"
            f"  Volatility Factor: {vol_factor:.2f} (ATR={atr_percent:.2%})\n"
            f"  Drawdown Factor: {dd_factor:.2f} (DD={current_dd:.2%})\n"
            f"  Consecutive Loss Factor: {cl_factor:.2f} ({consecutive_losses} losses)\n"
            f"  Max Daily Loss: {self.max_daily_loss:.1%}"
        )
        
        return summary
