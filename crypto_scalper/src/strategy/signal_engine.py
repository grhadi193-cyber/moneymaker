"""Scalping signal generation engine."""

from typing import Dict, Optional, Tuple
from src.utils.logger import get_logger


logger = get_logger(__name__)


class SignalEngine:
    """
    Generates trading signals based on technical indicators.
    
    Entry logic:
    - LONG: EMA(9) > EMA(21) on 3m + RSI(7) < 30 on 1m + volume confirmation
    - SHORT: EMA(9) < EMA(21) on 3m + RSI(7) > 70 on 1m + volume confirmation
    """
    
    def __init__(self, indicator_config: Dict, filter_config: Dict):
        """Initialize signal engine.
        
        Args:
            indicator_config: Indicator parameters
            filter_config: Entry filter parameters
        """
        self.indicator_config = indicator_config
        self.filter_config = filter_config
        
        self.rsi_oversold = indicator_config["rsi_oversold"]
        self.rsi_overbought = indicator_config["rsi_overbought"]
        self.volume_multiplier = indicator_config["volume_multiplier"]
        self.max_spread = filter_config["max_spread_percent"]
        self.min_volume_24h = filter_config["min_volume_24h"]
    
    def check_trend(
        self,
        ema_fast: float,
        ema_slow: float
    ) -> Optional[str]:
        """Determine trend direction from EMAs.
        
        Args:
            ema_fast: Fast EMA value
            ema_slow: Slow EMA value
            
        Returns:
            'BULLISH', 'BEARISH', or None if invalid
        """
        if ema_fast is None or ema_slow is None:
            return None
        
        if ema_fast > ema_slow:
            return 'BULLISH'
        elif ema_fast < ema_slow:
            return 'BEARISH'
        else:
            return 'NEUTRAL'
    
    def check_rsi_trigger(
        self,
        rsi: float,
        side: str
    ) -> bool:
        """Check if RSI is at trigger level.
        
        Args:
            rsi: RSI value
            side: 'LONG' or 'SHORT'
            
        Returns:
            True if RSI confirms entry
        """
        if rsi is None:
            return False
        
        if side == 'LONG':
            return rsi <= self.rsi_oversold
        else:  # SHORT
            return rsi >= self.rsi_overbought
    
    def check_volume_confirmation(
        self,
        current_volume: float,
        average_volume: float
    ) -> bool:
        """Check if volume confirms the move.
        
        Args:
            current_volume: Current candle volume
            average_volume: Average volume (MA)
            
        Returns:
            True if volume is sufficient
        """
        if current_volume is None or average_volume is None:
            return False
        
        if average_volume == 0:
            return False
        
        volume_ratio = current_volume / average_volume
        return volume_ratio >= self.volume_multiplier
    
    def check_spread_filter(
        self,
        spread_percent: float
    ) -> bool:
        """Check if spread is within acceptable range.
        
        Args:
            spread_percent: Current bid-ask spread percentage
            
        Returns:
            True if spread is acceptable
        """
        return spread_percent <= self.max_spread
    
    def calculate_setup_quality(
        self,
        ema_fast: float,
        ema_slow: float,
        rsi: float,
        volume_ratio: float,
        spread_percent: float,
        side: str
    ) -> float:
        """Calculate setup quality score for risk engine.
        
        Args:
            ema_fast: Fast EMA
            ema_slow: Slow EMA
            rsi: RSI value
            volume_ratio: Current/average volume
            spread_percent: Spread percentage
            side: 'LONG' or 'SHORT'
            
        Returns:
            Quality score (0.5 to 1.5)
        """
        # Trend strength (EMA divergence)
        if ema_slow != 0:
            ema_divergence = abs(ema_fast - ema_slow) / ema_slow
        else:
            ema_divergence = 0.0
        
        # Normalize to 0-1 (assuming 2% is strong trend)
        trend_strength = min(ema_divergence / 0.02, 1.0)
        
        # RSI extremeness
        if side == 'LONG':
            rsi_extreme = max(0, (self.rsi_oversold - rsi) / self.rsi_oversold)
        else:
            rsi_extreme = max(0, (rsi - self.rsi_overbought) / (100 - self.rsi_overbought))
        
        rsi_extreme = min(rsi_extreme, 1.0)
        
        # Import here to avoid circular dependency
        from src.risk.risk_engine import RiskEngine
        
        # Create temporary risk engine just for quality calculation
        # This is a bit hacky but avoids circular imports
        temp_config = {
            "setup_quality": {"min_score": 0.5, "max_score": 1.5}
        }
        
        # We'll calculate quality directly instead
        base_score = 1.0
        
        # Trend bonus
        trend_bonus = min(trend_strength * 0.2, 0.2)
        
        # RSI bonus
        rsi_bonus = min(rsi_extreme * 0.2, 0.2)
        
        # Volume bonus
        if volume_ratio > 1.5:
            volume_bonus = 0.1
        elif volume_ratio > 1.0:
            volume_bonus = 0.05
        else:
            volume_bonus = -0.1
        
        # Spread penalty
        if spread_percent < 0.02:
            spread_penalty = 0.0
        elif spread_percent < 0.05:
            spread_penalty = -0.05
        else:
            spread_penalty = -0.2
        
        quality = base_score + trend_bonus + rsi_bonus + volume_bonus + spread_penalty
        
        return max(0.5, min(1.5, quality))
    
    def generate_signal(
        self,
        df_1m: Dict,
        df_3m: Dict,
        spread_percent: float,
        volume_24h: float = 0
    ) -> Tuple[Optional[str], str, float]:
        """
        Generate trading signal from market data.
        
        Args:
            df_1m: Latest 1m indicator values
            df_3m: Latest 3m indicator values
            spread_percent: Current spread
            volume_24h: 24h trading volume
            
        Returns:
            Tuple of (signal, reason, setup_quality)
            signal: 'LONG', 'SHORT', or None
            reason: Explanation string
            setup_quality: Quality score
        """
        reasons = []
        
        # Check liquidity filter
        if volume_24h > 0 and volume_24h < self.min_volume_24h:
            return None, f"Low liquidity: ${volume_24h:,.0f} < ${self.min_volume_24h:,.0f}", 0.0
        
        # Check spread filter
        if not self.check_spread_filter(spread_percent):
            return None, f"Spread too wide: {spread_percent:.3f}% > {self.max_spread:.3f}%", 0.0
        
        # Get trend from 3m
        trend_3m = self.check_trend(
            df_3m.get("ema_fast"),
            df_3m.get("ema_slow")
        )
        
        if trend_3m is None:
            return None, "Insufficient data for trend", 0.0
        
        reasons.append(f"Trend (3m): {trend_3m}")
        
        # Check for LONG signal
        if trend_3m == 'BULLISH':
            rsi_1m = df_1m.get("rsi")
            
            if self.check_rsi_trigger(rsi_1m, 'LONG'):
                # Check volume
                volume_confirmed = self.check_volume_confirmation(
                    df_1m.get("volume"),
                    df_1m.get("volume_ma")
                )
                
                if volume_confirmed:
                    quality = self.calculate_setup_quality(
                        df_3m.get("ema_fast"),
                        df_3m.get("ema_slow"),
                        rsi_1m,
                        df_1m.get("volume", 0) / max(df_1m.get("volume_ma", 1), 1),
                        spread_percent,
                        'LONG'
                    )
                    
                    reason = "; ".join(reasons) + f"; RSI={rsi_1m:.1f}; Volume confirmed"
                    return 'LONG', reason, quality
                else:
                    return None, "Volume not confirmed", 0.0
        
        # Check for SHORT signal
        elif trend_3m == 'BEARISH':
            rsi_1m = df_1m.get("rsi")
            
            if self.check_rsi_trigger(rsi_1m, 'SHORT'):
                # Check volume
                volume_confirmed = self.check_volume_confirmation(
                    df_1m.get("volume"),
                    df_1m.get("volume_ma")
                )
                
                if volume_confirmed:
                    quality = self.calculate_setup_quality(
                        df_3m.get("ema_fast"),
                        df_3m.get("ema_slow"),
                        rsi_1m,
                        df_1m.get("volume", 0) / max(df_1m.get("volume_ma", 1), 1),
                        spread_percent,
                        'SHORT'
                    )
                    
                    reason = "; ".join(reasons) + f"; RSI={rsi_1m:.1f}; Volume confirmed"
                    return 'SHORT', reason, quality
                else:
                    return None, "Volume not confirmed", 0.0
        
        # No signal
        if trend_3m == 'NEUTRAL':
            return None, "No clear trend (EMAs converging)", 0.0
        else:
            return None, f"RSI not at trigger level ({df_1m.get('rsi', 0):.1f})", 0.0
    
    def get_exit_levels(
        self,
        entry_price: float,
        atr: float,
        side: str
    ) -> Dict[str, float]:
        """Calculate stop loss and take profit levels.
        
        Args:
            entry_price: Entry price
            atr: ATR value
            side: 'LONG' or 'SHORT'
            
        Returns:
            Dictionary with stop_loss and take_profit prices
        """
        sl_multiplier = self.indicator_config.get("atr_multiplier_sl", 1.5)
        tp_multiplier = self.indicator_config.get("atr_multiplier_tp", 2.0)
        
        stop_distance = atr * sl_multiplier
        take_profit_distance = atr * tp_multiplier
        
        if side == 'LONG':
            stop_loss = entry_price - stop_distance
            take_profit = entry_price + take_profit_distance
        else:  # SHORT
            stop_loss = entry_price + stop_distance
            take_profit = entry_price - take_profit_distance
        
        return {
            "stop_loss": max(0, stop_loss),
            "take_profit": max(0, take_profit)
        }
