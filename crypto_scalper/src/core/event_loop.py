"""Main trading event loop."""

import time
from typing import Optional
from datetime import datetime
from src.utils.logger import get_logger, TradeLogger
from src.core.state import TradingState


logger = get_logger(__name__)


class TradingLoop:
    """
    Main trading loop coordinator.
    
    Orchestrates:
    - Data fetching
    - Signal generation
    - Kimi validation
    - Risk calculation
    - Order execution
    - Position monitoring
    """
    
    def __init__(
        self,
        config,
        market_fetcher,
        indicator_calc,
        signal_engine,
        kimi_gate,
        risk_engine,
        portfolio_tracker,
        order_manager,
        trade_logger: TradeLogger
    ):
        """Initialize trading loop.
        
        Args:
            config: Configuration object
            market_fetcher: MarketDataFetcher instance
            indicator_calc: IndicatorCalculator instance
            signal_engine: SignalEngine instance
            kimi_gate: KimiGate instance
            risk_engine: RiskEngine instance
            portfolio_tracker: PortfolioTracker instance
            order_manager: OrderManager instance
            trade_logger: TradeLogger instance
        """
        self.config = config
        self.fetcher = market_fetcher
        self.indicators = indicator_calc
        self.signal_engine = signal_engine
        self.kimi_gate = kimi_gate
        self.risk_engine = risk_engine
        self.portfolio = portfolio_tracker
        self.order_manager = order_manager
        self.trade_logger = trade_logger
        
        self.state = TradingState()
        self.symbol = config.get_symbol()
        self.leverage = config.get("trading", "leverage", default=10)
        self.max_trades_per_day = config.get("trading", "max_trades_per_day", default=20)
        
        self._running = False
        self._last_loop_time = 0
        self._loop_interval = 5  # Seconds between loops
    
    def _fetch_and_compute_indicators(self) -> bool:
        """Fetch data and compute indicators.
        
        Returns:
            True if successful
        """
        try:
            # Fetch OHLCV data
            df_1m = self.fetcher.fetch_ohlcv(self.symbol, "1m", limit=100)
            df_3m = self.fetcher.fetch_ohlcv(self.symbol, "3m", limit=100)
            
            if df_1m.empty or df_3m.empty:
                logger.warning("Empty candle data received")
                return False
            
            # Compute indicators
            indicator_config = self.config.get_indicator_config()
            
            df_1m = self.indicators.compute_all(df_1m, indicator_config)
            df_3m = self.indicators.compute_all(df_3m, indicator_config)
            
            # Get latest values
            ind_1m = self.indicators.get_indicator_values(df_1m, indicator_config, "1m")
            ind_3m = self.indicators.get_indicator_values(df_3m, indicator_config, "3m")
            
            if ind_1m is None or ind_3m is None:
                logger.warning("Could not compute indicators")
                return False
            
            # Get current price and spread
            ticker = self.fetcher.fetch_ticker(self.symbol)
            current_price = float(ticker.get("last", ind_1m["close"]))
            spread = self.fetcher.get_spread(self.symbol)
            
            # Update state
            self.state.update_market_data(
                price=current_price,
                spread=spread,
                volume_24h=float(ticker.get("volume24h", 0)),
                indicators_1m=ind_1m,
                indicators_3m=ind_3m
            )
            
            return True
            
        except Exception as e:
            logger.error(f"Error fetching data: {e}")
            self.state.record_error(str(e))
            return False
    
    def _generate_signal(self) -> None:
        """Generate trading signal."""
        try:
            ind_1m = self.state.indicators_1m
            ind_3m = self.state.indicators_3m
            
            if ind_1m is None or ind_3m is None:
                return
            
            # Generate raw signal
            signal, reason, quality = self.signal_engine.generate_signal(
                df_1m=ind_1m,
                df_3m=ind_3m,
                spread_percent=self.state.spread_percent,
                volume_24h=self.state.volume_24h
            )
            
            # Get Kimi validation
            kimi_regime = None
            
            if signal is not None and self.kimi_gate.enabled:
                summary = self.kimi_gate.get_summary_for_kimi(
                    df_1m=ind_1m,
                    df_3m=ind_3m,
                    price=self.state.current_price,
                    symbol=self.symbol,
                    recent_pnl=f"Daily PnL: ${self.state.daily_pnl:.2f}"
                )
                
                kimi_regime = self.kimi_gate.classify_regime(**summary)
                
                # Validate signal with Kimi
                if not self.kimi_gate.validate_signal(signal, kimi_regime):
                    signal = None
                    reason = "Kimi veto: regime mismatch"
            
            # Update state
            self.state.update_signal(signal, reason, quality, kimi_regime)
            
            if signal:
                logger.info(f"Signal generated: {signal} - {reason}")
            else:
                logger.debug(f"No signal: {reason}")
                
        except Exception as e:
            logger.error(f"Error generating signal: {e}")
            self.state.record_error(str(e))
    
    def _execute_trade(self) -> None:
        """Execute trade if signal is valid."""
        try:
            signal = self.state.current_signal
            
            if signal is None:
                return
            
            # Check safety limits
            if self.portfolio.get_daily_trade_count() >= self.max_trades_per_day:
                logger.warning("Max daily trades reached")
                return
            
            if not self.risk_engine.check_daily_loss_limit(
                self.state.daily_pnl,
                self.portfolio.daily_start_equity
            ):
                logger.error("Daily loss limit breached")
                return
            
            if self.state.is_in_cooldown():
                logger.info("In cooldown period")
                return
            
            # Check if already have position
            if self.order_manager.has_active_position():
                logger.debug("Already have active position")
                return
            
            # Calculate position size
            ind_1m = self.state.indicators_1m
            
            atr = ind_1m.get("atr", 0)
            atr_pct = (atr / self.state.current_price * 100) if self.state.current_price > 0 else 0
            
            position_size, stop_distance, risk_factors = self.risk_engine.calculate_position_size(
                account_equity=self.state.account_equity,
                entry_price=self.state.current_price,
                atr=atr,
                atr_percent=atr_pct,
                current_drawdown=self.state.current_drawdown,
                consecutive_losses=self.state.consecutive_losses,
                setup_quality=self.state.setup_quality,
                leverage=self.leverage
            )
            
            if position_size <= 0:
                logger.warning("Position size calculated as 0, skipping trade")
                return
            
            # Calculate exit levels
            exit_levels = self.signal_engine.get_exit_levels(
                entry_price=self.state.current_price,
                atr=atr,
                side=signal
            )
            
            # Execute order
            success = self.order_manager.open_position(
                side=signal,
                quantity=position_size,
                entry_price=self.state.current_price,
                stop_loss=exit_levels["stop_loss"],
                take_profit=exit_levels["take_profit"]
            )
            
            if success:
                self.state.record_trade()
                
                # Log to trade journal
                self.trade_logger.log_trade(
                    timestamp=datetime.now().isoformat(),
                    symbol=self.symbol,
                    side=signal,
                    entry_price=self.state.current_price,
                    exit_price=None,
                    position_size=position_size,
                    pnl=None,
                    pnl_percent=None,
                    setup_quality=self.state.setup_quality,
                    kimi_regime=self.state.kimi_regime or "BYPASS",
                    risk_factors=risk_factors,
                    exit_reason=None,
                    notes=self.state.signal_reason
                )
                
        except Exception as e:
            logger.error(f"Error executing trade: {e}")
            self.state.record_error(str(e))
    
    def _monitor_position(self) -> None:
        """Monitor and manage active position."""
        try:
            if not self.order_manager.has_active_position():
                return
            
            # Check for exit conditions
            exit_reason = self.order_manager.monitor_position(self.state.current_price)
            
            if exit_reason:
                # Close position
                pnl = self.order_manager.close_position(exit_reason)
                
                if pnl is not None:
                    # Record in portfolio
                    pos = self.order_manager.get_position_info()
                    
                    self.portfolio.record_trade(
                        symbol=self.symbol,
                        side=pos["side"],
                        entry_price=pos["entry_price"],
                        exit_price=pos["exit_price"],
                        position_size=pos["quantity"],
                        pnl=pnl,
                        exit_reason=exit_reason
                    )
                    
                    # Update state
                    self.state.update_risk_state(
                        equity=self.portfolio.current_equity,
                        drawdown=self.portfolio.get_current_drawdown(),
                        consecutive_losses=self.portfolio.get_consecutive_losses(),
                        daily_pnl=self.portfolio.daily_pnl,
                        daily_trades=self.portfolio.get_daily_trade_count()
                    )
                    
                    # Set cooldown if loss
                    if pnl < 0:
                        self.state.set_cooldown(minutes=5)
                    
                    # Update trade journal
                    self.trade_logger.log_trade(
                        timestamp=datetime.now().isoformat(),
                        symbol=self.symbol,
                        side=pos["side"],
                        entry_price=pos["entry_price"],
                        exit_price=pos["exit_price"],
                        position_size=pos["quantity"],
                        pnl=pnl,
                        pnl_percent=(pnl / (pos["entry_price"] * pos["quantity"]) * 100) if pos["entry_price"] > 0 else 0,
                        setup_quality=self.state.setup_quality,
                        kimi_regime=self.state.kimi_regime or "BYPASS",
                        risk_factors={},
                        exit_reason=exit_reason,
                        notes=""
                    )
                    
        except Exception as e:
            logger.error(f"Error monitoring position: {e}")
            self.state.record_error(str(e))
    
    def _update_portfolio_state(self) -> None:
        """Update portfolio-related state."""
        try:
            # Query balance from exchange
            balance = self.fetcher._request("GET", "/capi/v3/sim/account/balance")
            
            if balance and "data" in balance:
                data = balance["data"]
                equity = float(data.get("available", 0)) + float(data.get("unrealized_pnl", 0))
                
                self.state.account_equity = equity
                self.portfolio.update_equity(equity)
                
                # Update risk state
                self.state.update_risk_state(
                    equity=equity,
                    drawdown=self.portfolio.get_current_drawdown(),
                    consecutive_losses=self.portfolio.get_consecutive_losses(),
                    daily_pnl=self.portfolio.daily_pnl,
                    daily_trades=self.portfolio.get_daily_trade_count()
                )
                
        except Exception as e:
            logger.debug(f"Could not update balance: {e}")
    
    def run_once(self) -> bool:
        """Run one iteration of the trading loop.
        
        Returns:
            True if loop completed successfully
        """
        try:
            # Fetch data and compute indicators
            if not self._fetch_and_compute_indicators():
                return False
            
            # Update portfolio state
            self._update_portfolio_state()
            
            # Monitor existing position first
            self._monitor_position()
            
            # Only generate signals if flat
            if not self.order_manager.has_active_position():
                self._generate_signal()
                self._execute_trade()
            
            # Update position state
            if self.order_manager.has_active_position():
                pos = self.order_manager.get_position_info()
                unrealized = self.order_manager.get_unrealized_pnl(self.state.current_price)
                
                self.state.update_position(
                    has_position=True,
                    side=pos["side"],
                    size=pos["quantity"],
                    entry=pos["entry_price"],
                    unrealized_pnl=unrealized
                )
            else:
                self.state.update_position(has_position=False)
            
            # Print status periodically
            if int(time.time()) % 60 == 0:
                self.state.print_status()
            
            return True
            
        except Exception as e:
            logger.error(f"Loop error: {e}")
            self.state.record_error(str(e))
            return False
    
    def run(self, duration_minutes: Optional[int] = None) -> None:
        """Run the trading loop.
        
        Args:
            duration_minutes: How long to run (None for indefinite)
        """
        logger.info("Starting trading loop...")
        self._running = True
        self.state.is_running = True
        
        start_time = time.time()
        max_duration = duration_minutes * 60 if duration_minutes else None
        
        try:
            while self._running:
                loop_start = time.time()
                
                # Run one iteration
                self.run_once()
                
                # Check duration limit
                if max_duration:
                    elapsed = time.time() - start_time
                    if elapsed >= max_duration:
                        logger.info(f"Duration limit reached ({duration_minutes} minutes)")
                        break
                
                # Sleep until next loop
                elapsed_loop = time.time() - loop_start
                sleep_time = max(0, self._loop_interval - elapsed_loop)
                
                if sleep_time > 0:
                    time.sleep(sleep_time)
            
        except KeyboardInterrupt:
            logger.info("Interrupted by user")
        finally:
            self.stop()
    
    def stop(self) -> None:
        """Stop the trading loop."""
        logger.info("Stopping trading loop...")
        self._running = False
        self.state.is_running = False
        
        # Close any open positions
        if self.order_manager.has_active_position():
            logger.info("Closing open position...")
            self.order_manager.close_position("SYSTEM_SHUTDOWN")
        
        # Print final summary
        self.portfolio.print_summary()
        
        logger.info("Trading loop stopped")
