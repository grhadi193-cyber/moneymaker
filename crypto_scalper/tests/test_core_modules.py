#!/usr/bin/env python3
"""
Unit tests for the crypto scalping system.

Run with: pytest tests/ -v
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.indicators import IndicatorCalculator
from src.risk.risk_engine import RiskEngine
from src.risk.portfolio_tracker import PortfolioTracker
from src.strategy.signal_engine import SignalEngine


class TestIndicatorCalculator:
    """Tests for technical indicator calculations."""

    def setup_method(self):
        """Setup test data."""
        self.calc = IndicatorCalculator()
        
        # Create sample OHLCV data
        dates = pd.date_range(start='2024-01-01', periods=100, freq='1min')
        np.random.seed(42)
        
        self.df = pd.DataFrame({
            'open': 100 + np.cumsum(np.random.randn(100) * 0.5),
            'high': 100 + np.cumsum(np.random.randn(100) * 0.5) + np.abs(np.random.randn(100)),
            'low': 100 + np.cumsum(np.random.randn(100) * 0.5) - np.abs(np.random.randn(100)),
            'close': 100 + np.cumsum(np.random.randn(100) * 0.5),
            'volume': np.random.randint(1000, 10000, 100),
        }, index=dates)

    def test_ema_calculation(self):
        """Test EMA calculation."""
        df = self.calc.compute_ema(self.df, period=9, column='close')
        assert 'EMA_9' in df.columns
        assert not df['EMA_9'].isna().all()
        # EMA should be close to price
        assert (df['EMA_9'].iloc[-1] > df['close'].iloc[-1] * 0.9)
        assert (df['EMA_9'].iloc[-1] < df['close'].iloc[-1] * 1.1)

    def test_rsi_calculation(self):
        """Test RSI calculation."""
        df = self.calc.compute_rsi(self.df, period=7, column='close')
        assert 'RSI_7' in df.columns
        # RSI should be between 0 and 100
        rsi_values = df['RSI_7'].dropna()
        assert (rsi_values >= 0).all()
        assert (rsi_values <= 100).all()

    def test_atr_calculation(self):
        """Test ATR calculation."""
        df = self.calc.compute_atr(self.df, period=14)
        assert 'ATR_14' in df.columns
        # ATR should be positive
        atr_values = df['ATR_14'].dropna()
        assert (atr_values > 0).all()

    def test_compute_all(self):
        """Test computing all indicators at once."""
        df = self.calc.compute_all(self.df)
        assert 'EMA_9' in df.columns
        assert 'EMA_21' in df.columns
        assert 'RSI_7' in df.columns
        assert 'ATR_14' in df.columns
        assert 'VOLUME_MA_20' in df.columns


class TestRiskEngine:
    """Tests for risk management engine."""

    def setup_method(self):
        """Setup risk engine with default config."""
        config = {
            'base_risk_percent': 1.0,
            'max_daily_loss_percent': 3.0,
            'max_trades_per_day': 20,
            'atr_multiplier_stop': 1.5,
            'volatility_threshold_low': 0.005,
            'volatility_threshold_high': 0.02,
            'volatility_regime': {
                'low_threshold': 0.005,
                'high_threshold': 0.02,
                'low_factor': 1.2,
                'normal_factor': 1.0,
                'high_factor': 0.5,
            },
            'drawdown_throttle': {
                'threshold_1': 0.05,
                'threshold_2': 0.10,
                'threshold_3': 0.15,
                'factor_1': 0.7,
                'factor_2': 0.4,
                'factor_3': 0.0,
            },
            'consecutive_loss_throttle': {
                'loss_1_2_factor': 0.8,
                'loss_3_4_factor': 0.5,
                'loss_5_plus_factor': 0.0,
            },
        }
        self.risk_engine = RiskEngine(config)

    def test_position_size_calculation(self):
        """Test basic position sizing."""
        result = self.risk_engine.calculate_position_size(
            account_equity=10000,
            atr=50,
            current_price=50000,
            setup_quality=1.0,
        )
        assert result['should_trade'] == True
        assert result['position_size'] > 0
        assert result['stop_distance'] > 0

    def test_drawdown_throttle(self):
        """Test drawdown-based position reduction."""
        # No drawdown - full size
        result1 = self.risk_engine.calculate_position_size(
            account_equity=10000,
            atr=50,
            current_price=50000,
            setup_quality=1.0,
            current_drawdown=0.0,
        )
        
        # 10% drawdown - reduced size
        result2 = self.risk_engine.calculate_position_size(
            account_equity=10000,
            atr=50,
            current_price=50000,
            setup_quality=1.0,
            current_drawdown=0.10,
        )
        
        assert result2['position_size'] < result1['position_size']

    def test_consecutive_loss_throttle(self):
        """Test consecutive loss throttling."""
        # No losses
        result1 = self.risk_engine.calculate_position_size(
            account_equity=10000,
            atr=50,
            current_price=50000,
            setup_quality=1.0,
            consecutive_losses=0,
        )
        
        # 3 consecutive losses
        result2 = self.risk_engine.calculate_position_size(
            account_equity=10000,
            atr=50,
            current_price=50000,
            setup_quality=1.0,
            consecutive_losses=3,
        )
        
        assert result2['position_size'] < result1['position_size']

    def test_daily_loss_kill_switch(self):
        """Test daily loss kill switch."""
        result = self.risk_engine.calculate_position_size(
            account_equity=10000,
            atr=50,
            current_price=50000,
            setup_quality=1.0,
            daily_pnl=-400,  # -4% loss
        )
        
        assert result['should_trade'] == False


class TestPortfolioTracker:
    """Tests for portfolio tracking."""

    def setup_method(self):
        """Setup portfolio tracker."""
        self.tracker = PortfolioTracker(initial_equity=10000)

    def test_initial_state(self):
        """Test initial portfolio state."""
        assert self.tracker.current_equity == 10000
        assert self.tracker.current_drawdown == 0.0
        assert self.tracker.daily_pnl == 0.0

    def test_record_trade_profit(self):
        """Test recording a profitable trade."""
        self.tracker.record_trade(pnl=100, fees=5, slippage=2)
        assert self.tracker.daily_pnl > 0
        assert self.tracker.current_equity > 10000

    def test_record_trade_loss(self):
        """Test recording a losing trade."""
        self.tracker.record_trade(pnl=-150, fees=5, slippage=2)
        assert self.tracker.daily_pnl < 0
        assert self.tracker.current_drawdown > 0

    def test_max_drawdown_tracking(self):
        """Test maximum drawdown tracking."""
        # Record profit then loss
        self.tracker.record_trade(pnl=500, fees=5, slippage=2)
        peak = self.tracker.current_equity
        self.tracker.record_trade(pnl=-600, fees=5, slippage=2)
        
        assert self.tracker.max_drawdown > 0


class TestSignalEngine:
    """Tests for signal generation."""

    def setup_method(self):
        """Setup signal engine."""
        indicator_config = {
            'ema_fast': 9,
            'ema_slow': 21,
            'rsi_period': 7,
            'rsi_oversold': 30,
            'rsi_overbought': 70,
            'volume_multiplier': 1.5,
        }
        filter_config = {
            'max_spread_percent': 0.05,
            'min_volume_24h': 1000000,
        }
        self.signal_engine = SignalEngine(indicator_config, filter_config)

    def test_no_signal_insufficient_data(self):
        """Test that no signal is generated with insufficient data."""
        dates = pd.date_range(start='2024-01-01', periods=10, freq='1min')
        df = pd.DataFrame({
            'open': np.random.randn(10) * 0.5 + 100,
            'high': np.random.randn(10) * 0.5 + 100,
            'low': np.random.randn(10) * 0.5 + 100,
            'close': np.random.randn(10) * 0.5 + 100,
            'volume': np.random.randint(1000, 10000, 10),
        }, index=dates)
        
        df = IndicatorCalculator().compute_all(df)
        signal = self.signal_engine.generate_signal(df, df.iloc[-1])
        
        assert signal['action'] == 'NO_TRADE'

    def test_long_signal_conditions(self):
        """Test long signal generation conditions."""
        # Create data with clear uptrend and oversold RSI
        dates = pd.date_range(start='2024-01-01', periods=100, freq='1min')
        
        # Uptrending prices
        close_prices = 100 + np.linspace(0, 10, 100) + np.random.randn(100) * 0.3
        
        df = pd.DataFrame({
            'open': close_prices,
            'high': close_prices + np.abs(np.random.randn(100)) * 0.5,
            'low': close_prices - np.abs(np.random.randn(100)) * 0.5,
            'close': close_prices,
            'volume': np.random.randint(5000, 10000, 100),
        }, index=dates)
        
        df = IndicatorCalculator().compute_all(df)
        
        # Make last candle have high volume
        df.iloc[-1, df.columns.get_loc('volume')] = df['VOLUME_MA_20'].iloc[-1] * 2
        
        signal = self.signal_engine.generate_signal(df, df.iloc[-1])
        
        # Should at least process without error
        assert 'action' in signal
        assert signal['action'] in ['LONG', 'SHORT', 'NO_TRADE']


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
