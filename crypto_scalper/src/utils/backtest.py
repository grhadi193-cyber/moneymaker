"""Walk-forward backtesting module with fee/slippage modeling."""

import pandas as pd
import numpy as np
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from datetime import datetime
import logging

from src.data.indicators import IndicatorCalculator
from src.strategy.signal_engine import SignalEngine
from src.risk.risk_engine import RiskEngine


@dataclass
class Trade:
    """Represents a single trade in backtest."""
    entry_time: datetime
    exit_time: datetime
    side: str  # 'LONG' or 'SHORT'
    entry_price: float
    exit_price: float
    position_size: float
    pnl: float
    pnl_pct: float
    fees: float
    slippage: float
    setup_quality: float
    exit_reason: str


@dataclass
class BacktestResult:
    """Container for backtest performance metrics."""
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: float
    total_fees: float
    total_slippage: float
    net_pnl: float
    max_drawdown: float
    sharpe_ratio: float
    profit_factor: float
    avg_trade_pnl: float
    avg_winner: float
    avg_loser: float
    largest_winner: float
    largest_loser: float
    avg_holding_time_minutes: float
    trades: List[Trade]
    equity_curve: pd.Series


class Backtester:
    """Walk-forward backtesting engine with realistic assumptions."""

    def __init__(
        self,
        initial_equity: float = 10000.0,
        maker_fee: float = 0.0002,  # 0.02%
        taker_fee: float = 0.0005,  # 0.05%
        slippage_bps: float = 2.0,  # 2 basis points
        leverage: int = 10,
    ):
        """Initialize backtester.

        Args:
            initial_equity: Starting account equity
            maker_fee: Maker fee rate (default 0.02%)
            taker_fee: Taker fee rate (default 0.05%)
            slippage_bps: Assumed slippage in basis points
            leverage: Default leverage for position sizing
        """
        self.initial_equity = initial_equity
        self.maker_fee = maker_fee
        self.taker_fee = taker_fee
        self.slippage_bps = slippage_bps / 10000.0
        self.leverage = leverage
        self.logger = logging.getLogger(__name__)

    def run(
        self,
        data: pd.DataFrame,
        signal_engine: SignalEngine,
        risk_engine: RiskEngine,
        indicator_calc: IndicatorCalculator,
        walk_forward_windows: int = 5,
    ) -> BacktestResult:
        """Run walk-forward backtest.

        Args:
            data: OHLCV DataFrame with datetime index
            signal_engine: Signal generation engine
            risk_engine: Risk management engine
            indicator_calc: Indicator calculator
            walk_forward_windows: Number of walk-forward segments

        Returns:
            BacktestResult with performance metrics
        """
        if len(data) < 100:
            raise ValueError("Insufficient data for backtesting (need >= 100 candles)")

        # Split data into walk-forward windows
        window_size = len(data) // walk_forward_windows
        trades: List[Trade] = []
        equity = self.initial_equity
        peak_equity = equity

        self.logger.info(f"Starting backtest with {len(data)} candles")
        self.logger.info(f"Walk-forward windows: {walk_forward_windows}")

        for window_idx in range(walk_forward_windows):
            start_idx = window_idx * window_size
            end_idx = start_idx + window_size if window_idx < walk_forward_windows - 1 else len(data)

            window_data = data.iloc[start_idx:end_idx].copy()

            # Compute indicators for this window
            window_data = indicator_calc.compute_all(window_data)

            # Run backtest on this window
            window_trades, window_equity = self._backtest_window(
                data=window_data,
                signal_engine=signal_engine,
                risk_engine=risk_engine,
                starting_equity=equity,
            )

            trades.extend(window_trades)
            equity = window_equity
            peak_equity = max(peak_equity, equity)

            self.logger.info(
                f"Window {window_idx + 1}/{walk_forward_windows}: "
                f"{len(window_trades)} trades, equity: ${equity:.2f}"
            )

        # Calculate metrics
        result = self._calculate_metrics(trades, initial_equity=self.initial_equity)

        self.logger.info("=" * 60)
        self.logger.info("BACKTEST COMPLETE")
        self.logger.info(f"Total Trades: {result.total_trades}")
        self.logger.info(f"Win Rate: {result.win_rate:.2%}")
        self.logger.info(f"Net PnL: ${result.net_pnl:.2f} ({result.net_pnl / self.initial_equity:.2%})")
        self.logger.info(f"Max Drawdown: {result.max_drawdown:.2%}")
        self.logger.info(f"Sharpe Ratio: {result.sharpe_ratio:.2f}")
        self.logger.info("=" * 60)

        return result

    def _backtest_window(
        self,
        data: pd.DataFrame,
        signal_engine: SignalEngine,
        risk_engine: RiskEngine,
        starting_equity: float,
    ) -> Tuple[List[Trade], float]:
        """Backtest a single walk-forward window.

        Args:
            data: OHLCV data with indicators
            signal_engine: Signal generator
            risk_engine: Risk manager
            starting_equity: Equity at start of window

        Returns:
            Tuple of (list of trades, ending equity)
        """
        trades = []
        equity = starting_equity
        position = None  # {'side', 'size', 'entry_price', 'stop_loss', 'take_profit'}

        for i in range(len(data)):
            if position is not None:
                # Check exit conditions
                row = data.iloc[i]
                should_exit = False
                exit_reason = ""
                exit_price = row['close']

                if position['side'] == 'LONG':
                    if row['low'] <= position['stop_loss']:
                        should_exit = True
                        exit_price = position['stop_loss']
                        exit_reason = "STOP_LOSS"
                    elif row['high'] >= position['take_profit']:
                        should_exit = True
                        exit_price = position['take_profit']
                        exit_reason = "TAKE_PROFIT"
                else:  # SHORT
                    if row['high'] >= position['stop_loss']:
                        should_exit = True
                        exit_price = position['stop_loss']
                        exit_reason = "STOP_LOSS"
                    elif row['low'] <= position['take_profit']:
                        should_exit = True
                        exit_price = position['take_profit']
                        exit_reason = "TAKE_PROFIT"

                if should_exit:
                    # Close position
                    trade = self._execute_exit(
                        position=position,
                        exit_price=exit_price,
                        exit_time=row.name,
                        exit_reason=exit_reason,
                    )
                    trades.append(trade)
                    equity += trade.pnl
                    position = None

            # Check for new entry (only if no position)
            if position is None and i >= 20:  # Need enough history
                row = data.iloc[i]
                historical_data = data.iloc[max(0, i-100):i+1]

                signal = signal_engine.generate_signal(
                    df=historical_data,
                    current_row=row,
                )

                if signal['action'] != 'NO_TRADE':
                    # Calculate position size
                    atr = row.get('ATR_14', row['close'] * 0.01)
                    risk_params = {
                        'account_equity': equity,
                        'atr': atr,
                        'current_price': row['close'],
                        'setup_quality': signal.get('quality_score', 1.0),
                    }

                    size_info = risk_engine.calculate_position_size(**risk_params)

                    if size_info['should_trade'] and size_info['position_size'] > 0:
                        # Enter position
                        entry_price = row['close']
                        slippage = entry_price * self.slippage_bps

                        if signal['action'] == 'LONG':
                            entry_price += slippage
                            stop_distance = atr * 1.5
                            stop_loss = entry_price - stop_distance
                            take_profit = entry_price + (atr * 2.0)
                        else:  # SHORT
                            entry_price -= slippage
                            stop_distance = atr * 1.5
                            stop_loss = entry_price + stop_distance
                            take_profit = entry_price - (atr * 2.0)

                        position = {
                            'side': signal['action'],
                            'size': size_info['position_size'],
                            'entry_price': entry_price,
                            'stop_loss': stop_loss,
                            'take_profit': take_profit,
                            'entry_time': row.name,
                            'setup_quality': signal.get('quality_score', 1.0),
                        }

        return trades, equity

    def _execute_exit(
        self,
        position: Dict,
        exit_price: float,
        exit_time: datetime,
        exit_reason: str,
    ) -> Trade:
        """Execute trade exit and return Trade object.

        Args:
            position: Current position dict
            exit_price: Exit price (adjusted for slippage)
            exit_time: Exit timestamp
            exit_reason: Reason for exit

        Returns:
            Trade object with full details
        """
        side = position['side']
        size = position['size']
        entry_price = position['entry_price']

        # Apply slippage on exit
        slippage = exit_price * self.slippage_bps
        if side == 'LONG':
            exit_price -= slippage
        else:
            exit_price += slippage

        # Calculate PnL
        if side == 'LONG':
            pnl = (exit_price - entry_price) * size
        else:
            pnl = (entry_price - exit_price) * size

        pnl_pct = pnl / (entry_price * size) if entry_price * size > 0 else 0

        # Calculate fees (entry + exit)
        notional_entry = entry_price * size
        notional_exit = exit_price * size
        fees = (notional_entry + notional_exit) * self.taker_fee

        # Net PnL after fees
        net_pnl = pnl - fees

        holding_time = (exit_time - position['entry_time']).total_seconds() / 60.0

        return Trade(
            entry_time=position['entry_time'],
            exit_time=exit_time,
            side=side,
            entry_price=entry_price,
            exit_price=exit_price,
            position_size=size,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            fees=fees,
            slippage=slippage * size * 2,  # Entry + exit slippage
            setup_quality=position.get('setup_quality', 1.0),
            exit_reason=exit_reason,
        )

    def _calculate_metrics(self, trades: List[Trade], initial_equity: float) -> BacktestResult:
        """Calculate comprehensive performance metrics.

        Args:
            trades: List of completed trades
            initial_equity: Starting equity

        Returns:
            BacktestResult with all metrics
        """
        if not trades:
            return BacktestResult(
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                win_rate=0.0,
                total_pnl=0.0,
                total_fees=0.0,
                total_slippage=0.0,
                net_pnl=0.0,
                max_drawdown=0.0,
                sharpe_ratio=0.0,
                profit_factor=0.0,
                avg_trade_pnl=0.0,
                avg_winner=0.0,
                avg_loser=0.0,
                largest_winner=0.0,
                largest_loser=0.0,
                avg_holding_time_minutes=0.0,
                trades=[],
                equity_curve=pd.Series([initial_equity]),
            )

        # Basic counts
        total_trades = len(trades)
        winning_trades = sum(1 for t in trades if t.pnl > 0)
        losing_trades = sum(1 for t in trades if t.pnl <= 0)
        win_rate = winning_trades / total_trades if total_trades > 0 else 0.0

        # PnL totals
        total_pnl = sum(t.pnl for t in trades)
        total_fees = sum(t.fees for t in trades)
        total_slippage = sum(t.slippage for t in trades)
        net_pnl = total_pnl

        # Build equity curve
        equity_curve = [initial_equity]
        for trade in trades:
            equity_curve.append(equity_curve[-1] + trade.pnl)
        equity_series = pd.Series(equity_curve)

        # Max drawdown
        peak = equity_series.expanding(min_periods=1).max()
        drawdown = (equity_series - peak) / peak
        max_drawdown = abs(drawdown.min())

        # Sharpe ratio (annualized, assuming daily returns)
        returns = equity_series.pct_change().dropna()
        if len(returns) > 1 and returns.std() > 0:
            sharpe_ratio = (returns.mean() / returns.std()) * np.sqrt(252)
        else:
            sharpe_ratio = 0.0

        # Profit factor
        gross_profit = sum(t.pnl for t in trades if t.pnl > 0)
        gross_loss = abs(sum(t.pnl for t in trades if t.pnl < 0))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        # Average trade metrics
        avg_trade_pnl = total_pnl / total_trades if total_trades > 0 else 0.0
        avg_winner = gross_profit / winning_trades if winning_trades > 0 else 0.0
        avg_loser = gross_loss / losing_trades if losing_trades > 0 else 0.0

        winners = [t.pnl for t in trades if t.pnl > 0]
        losers = [t.pnl for t in trades if t.pnl < 0]
        largest_winner = max(winners) if winners else 0.0
        largest_loser = min(losers) if losers else 0.0

        # Holding time
        holding_times = [(t.exit_time - t.entry_time).total_seconds() / 60.0 for t in trades]
        avg_holding_time = sum(holding_times) / len(holding_times) if holding_times else 0.0

        return BacktestResult(
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            win_rate=win_rate,
            total_pnl=total_pnl,
            total_fees=total_fees,
            total_slippage=total_slippage,
            net_pnl=net_pnl,
            max_drawdown=max_drawdown,
            sharpe_ratio=sharpe_ratio,
            profit_factor=profit_factor,
            avg_trade_pnl=avg_trade_pnl,
            avg_winner=avg_winner,
            avg_loser=avg_loser,
            largest_winner=largest_winner,
            largest_loser=largest_loser,
            avg_holding_time_minutes=avg_holding_time,
            trades=trades,
            equity_curve=equity_series,
        )

    def export_trades(self, trades: List[Trade], filepath: str) -> None:
        """Export trade log to CSV.

        Args:
            trades: List of trades
            filepath: Output CSV path
        """
        if not trades:
            self.logger.warning("No trades to export")
            return

        df = pd.DataFrame([
            {
                'entry_time': t.entry_time,
                'exit_time': t.exit_time,
                'side': t.side,
                'entry_price': t.entry_price,
                'exit_price': t.exit_price,
                'position_size': t.position_size,
                'pnl': t.pnl,
                'pnl_pct': t.pnl_pct,
                'fees': t.fees,
                'slippage': t.slippage,
                'setup_quality': t.setup_quality,
                'exit_reason': t.exit_reason,
            }
            for t in trades
        ])

        df.to_csv(filepath, index=False)
        self.logger.info(f"Exported {len(trades)} trades to {filepath}")
