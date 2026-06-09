"""Technical indicator calculations."""

import numpy as np
import pandas as pd
from typing import Dict, Optional


class IndicatorCalculator:
    """Calculate technical indicators on OHLCV data."""
    
    @staticmethod
    def ema(series: pd.Series, period: int) -> pd.Series:
        """Calculate Exponential Moving Average.
        
        Args:
            series: Price series
            period: EMA period
            
        Returns:
            EMA series
        """
        return series.ewm(span=period, adjust=False).mean()
    
    @staticmethod
    def rsi(series: pd.Series, period: int = 14) -> pd.Series:
        """Calculate Relative Strength Index.
        
        Args:
            series: Price series (typically close)
            period: RSI period
            
        Returns:
            RSI series (0-100)
        """
        delta = series.diff()
        
        gain = delta.where(delta > 0, 0.0)
        loss = -delta.where(delta < 0, 0.0)
        
        avg_gain = gain.rolling(window=period, min_periods=period).mean()
        avg_loss = loss.rolling(window=period, min_periods=period).mean()
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        
        return rsi
    
    @staticmethod
    def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
        """Calculate Average True Range.
        
        Args:
            high: High price series
            low: Low price series
            close: Close price series
            period: ATR period
            
        Returns:
            ATR series
        """
        prev_close = close.shift(1)
        
        tr1 = high - low
        tr2 = (high - prev_close).abs()
        tr3 = (low - prev_close).abs()
        
        true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = true_range.rolling(window=period, min_periods=period).mean()
        
        return atr
    
    @staticmethod
    def volume_ma(volume: pd.Series, period: int = 20) -> pd.Series:
        """Calculate Volume Moving Average.
        
        Args:
            volume: Volume series
            period: MA period
            
        Returns:
            Volume MA series
        """
        return volume.rolling(window=period, min_periods=period).mean()
    
    @staticmethod
    def bollinger_bands(
        close: pd.Series,
        period: int = 20,
        std_dev: float = 2.0
    ) -> Dict[str, pd.Series]:
        """Calculate Bollinger Bands.
        
        Args:
            close: Close price series
            period: MA period
            std_dev: Standard deviation multiplier
            
        Returns:
            Dictionary with 'upper', 'middle', 'lower' bands
        """
        middle = close.rolling(window=period, min_periods=period).mean()
        std = close.rolling(window=period, min_periods=period).std()
        
        upper = middle + (std_dev * std)
        lower = middle - (std_dev * std)
        
        return {
            "upper": upper,
            "middle": middle,
            "lower": lower
        }
    
    @staticmethod
    def macd(
        close: pd.Series,
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9
    ) -> Dict[str, pd.Series]:
        """Calculate MACD indicator.
        
        Args:
            close: Close price series
            fast_period: Fast EMA period
            slow_period: Slow EMA period
            signal_period: Signal line period
            
        Returns:
            Dictionary with 'macd', 'signal', 'histogram'
        """
        ema_fast = close.ewm(span=fast_period, adjust=False).mean()
        ema_slow = close.ewm(span=slow_period, adjust=False).mean()
        
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal_period, adjust=False).mean()
        histogram = macd_line - signal_line
        
        return {
            "macd": macd_line,
            "signal": signal_line,
            "histogram": histogram
        }
    
    def compute_all(
        self,
        df: pd.DataFrame,
        config: Dict
    ) -> pd.DataFrame:
        """Compute all indicators needed for the strategy.
        
        Args:
            df: OHLCV DataFrame
            config: Indicator configuration dictionary
            
        Returns:
            DataFrame with all indicators added
        """
        result = df.copy()
        
        # EMAs
        result[f"ema_{config['ema_fast']}"] = self.ema(
            result["close"], config["ema_fast"]
        )
        result[f"ema_{config['ema_slow']}"] = self.ema(
            result["close"], config["ema_slow"]
        )
        
        # RSI
        result["rsi"] = self.rsi(
            result["close"], config["rsi_period"]
        )
        
        # ATR
        result["atr"] = self.atr(
            result["high"],
            result["low"],
            result["close"],
            config["atr_period"]
        )
        
        # Volume MA
        result["volume_ma"] = self.volume_ma(
            result["volume"], config["volume_ma_period"]
        )
        
        return result
    
    def get_indicator_values(
        self,
        df: pd.DataFrame,
        config: Dict,
        timeframe: str = "1m"
    ) -> Optional[Dict]:
        """Get latest indicator values from DataFrame.
        
        Args:
            df: DataFrame with OHLCV and indicators
            config: Indicator configuration
            timeframe: Timeframe label for logging
            
        Returns:
            Dictionary with latest indicator values or None
        """
        if df.empty or len(df) < max(
            config["ema_slow"],
            config["rsi_period"],
            config["atr_period"],
            config["volume_ma_period"]
        ):
            return None
        
        last_row = df.iloc[-1]
        
        return {
            "ema_fast": last_row.get(f"ema_{config['ema_fast']}", np.nan),
            "ema_slow": last_row.get(f"ema_{config['ema_slow']}", np.nan),
            "rsi": last_row.get("rsi", np.nan),
            "atr": last_row.get("atr", np.nan),
            "volume": last_row.get("volume", np.nan),
            "volume_ma": last_row.get("volume_ma", np.nan),
            "close": last_row.get("close", np.nan),
            "timestamp": last_row.name
        }
