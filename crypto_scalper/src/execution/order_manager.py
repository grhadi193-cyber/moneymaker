"""Order lifecycle management."""

from typing import Dict, List, Optional
from datetime import datetime, timedelta
from src.utils.logger import get_logger
from src.utils.helpers import calculate_pnl


logger = get_logger(__name__)


class OrderManager:
    """
    Manages order lifecycle: entry, exit, monitoring.
    
    Handles:
    - Opening positions with stop loss and take profit
    - Monitoring open positions
    - Closing positions (manual, stop loss, take profit, time exit)
    """
    
    def __init__(
        self,
        weex_client,
        symbol: str,
        leverage: int,
        exit_config: Dict
    ):
        """Initialize order manager.
        
        Args:
            weex_client: WeexClient instance
            symbol: Trading pair
            leverage: Leverage multiplier
            exit_config: Exit rule configuration
        """
        self.client = weex_client
        self.symbol = symbol
        self.leverage = leverage
        self.exit_config = exit_config
        
        self.time_exit_minutes = exit_config.get("time_exit_minutes", 15)
        self.trailing_after_1r = exit_config.get("trailing_stop_after_1r", True)
        self.breakeven_stop = exit_config.get("breakeven_stop", True)
        
        # Active position tracking
        self.active_position: Optional[Dict] = None
    
    def open_position(
        self,
        side: str,
        quantity: float,
        entry_price: float,
        stop_loss: float,
        take_profit: float
    ) -> bool:
        """Open a new position with SL and TP.
        
        Args:
            side: LONG or SHORT
            quantity: Position size
            entry_price: Expected entry price
            stop_loss: Stop loss price
            take_profit: Take profit price
            
        Returns:
            True if successful
        """
        # Determine order side for WEEX
        # For futures: BUY to open long, SELL to open short
        order_side = "BUY" if side == "LONG" else "SELL"
        
        # Place market order
        order_result = self.client.place_order(
            symbol=self.symbol,
            side=order_side,
            order_type="MARKET",
            quantity=quantity,
            leverage=self.leverage
        )
        
        if not order_result:
            logger.error("Failed to place entry order")
            return False
        
        # Get actual fill price
        order_id = order_result.get("orderId", "")
        
        # Query fills to get actual entry price
        fills = self.client.query_fills(self.symbol, order_id, limit=1)
        
        if fills and len(fills) > 0:
            actual_entry = float(fills[0].get("price", entry_price))
            filled_qty = float(fills[0].get("quantity", quantity))
        else:
            actual_entry = entry_price
            filled_qty = quantity
        
        # Store active position
        self.active_position = {
            "side": side,
            "entry_price": actual_entry,
            "quantity": filled_qty,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "entry_time": datetime.now(),
            "order_id": order_id,
            "highest_price": actual_entry if side == "LONG" else actual_entry,
            "lowest_price": actual_entry if side == "SHORT" else actual_entry,
            "status": "OPEN"
        }
        
        logger.info(
            f"Position opened: {side} {filled_qty} @ {actual_entry}, "
            f"SL={stop_loss}, TP={take_profit}"
        )
        
        return True
    
    def close_position(self, reason: str) -> Optional[float]:
        """Close the active position.
        
        Args:
            reason: Reason for closing
            
        Returns:
            PnL or None if no position
        """
        if not self.active_position or self.active_position["status"] != "OPEN":
            logger.warning("No active position to close")
            return None
        
        pos = self.active_position
        
        # Determine exit side (opposite of entry)
        exit_side = "SELL" if pos["side"] == "LONG" else "BUY"
        
        # Place market order to close
        order_result = self.client.place_order(
            symbol=self.symbol,
            side=exit_side,
            order_type="MARKET",
            quantity=pos["quantity"],
            leverage=self.leverage
        )
        
        if not order_result:
            logger.error("Failed to place exit order")
            return None
        
        # Get fill price
        order_id = order_result.get("orderId", "")
        fills = self.client.query_fills(self.symbol, order_id, limit=1)
        
        if fills and len(fills) > 0:
            exit_price = float(fills[0].get("price", 0))
        else:
            # Estimate exit price from ticker
            ticker = self.client._request("GET", "/capi/v3/sim/market/ticker", 
                                         params={"symbol": self.symbol})
            exit_price = float(ticker.get("data", {}).get("last", pos["entry_price"]))
        
        # Calculate PnL
        pnl = calculate_pnl(
            side=pos["side"],
            entry_price=pos["entry_price"],
            exit_price=exit_price,
            position_size=pos["quantity"],
            leverage=self.leverage
        )
        
        # Update position status
        pos["status"] = "CLOSED"
        pos["exit_price"] = exit_price
        pos["exit_time"] = datetime.now()
        pos["exit_reason"] = reason
        pos["pnl"] = pnl
        
        logger.info(
            f"Position closed: {reason}, Exit={exit_price}, PnL=${pnl:.2f}"
        )
        
        return pnl
    
    def monitor_position(self, current_price: float) -> Optional[str]:
        """Monitor position and check for exit conditions.
        
        Args:
            current_price: Current market price
            
        Returns:
            Exit reason if should close, None otherwise
        """
        if not self.active_position or self.active_position["status"] != "OPEN":
            return None
        
        pos = self.active_position
        
        # Update price extremes for trailing stop
        if pos["side"] == "LONG":
            if current_price > pos["highest_price"]:
                pos["highest_price"] = current_price
        else:
            if current_price < pos["lowest_price"]:
                pos["lowest_price"] = current_price
        
        # Check stop loss
        if pos["side"] == "LONG" and current_price <= pos["stop_loss"]:
            return "STOP_LOSS"
        elif pos["side"] == "SHORT" and current_price >= pos["stop_loss"]:
            return "STOP_LOSS"
        
        # Check take profit
        if pos["side"] == "LONG" and current_price >= pos["take_profit"]:
            return "TAKE_PROFIT"
        elif pos["side"] == "SHORT" and current_price <= pos["take_profit"]:
            return "TAKE_PROFIT"
        
        # Check time exit
        elapsed = datetime.now() - pos["entry_time"]
        if elapsed > timedelta(minutes=self.time_exit_minutes):
            return "TIME_EXIT"
        
        # Check breakeven stop (if enabled)
        if self.breakeven_stop:
            r_distance = abs(pos["take_profit"] - pos["entry_price"])
            
            if pos["side"] == "LONG":
                breakeven_trigger = pos["entry_price"] + (r_distance * 0.5)
                if current_price >= breakeven_trigger and pos["stop_loss"] < pos["entry_price"]:
                    # Move stop to breakeven
                    pos["stop_loss"] = pos["entry_price"]
                    logger.info(f"Stop moved to breakeven: {pos['stop_loss']}")
            else:
                breakeven_trigger = pos["entry_price"] - (r_distance * 0.5)
                if current_price <= breakeven_trigger and pos["stop_loss"] > pos["entry_price"]:
                    pos["stop_loss"] = pos["entry_price"]
                    logger.info(f"Stop moved to breakeven: {pos['stop_loss']}")
        
        # Check trailing stop (if enabled)
        if self.trailing_after_1r:
            r_distance = abs(pos["take_profit"] - pos["entry_price"])
            
            if pos["side"] == "LONG":
                profit = current_price - pos["entry_price"]
                if profit >= r_distance:  # After 1R profit
                    trailing_stop = pos["highest_price"] - r_distance
                    if trailing_stop > pos["stop_loss"]:
                        pos["stop_loss"] = trailing_stop
                        logger.info(f"Trailing stop updated: {pos['stop_loss']}")
            else:
                profit = pos["entry_price"] - current_price
                if profit >= r_distance:
                    trailing_stop = pos["lowest_price"] + r_distance
                    if trailing_stop < pos["stop_loss"]:
                        pos["stop_loss"] = trailing_stop
                        logger.info(f"Trailing stop updated: {pos['stop_loss']}")
        
        return None
    
    def has_active_position(self) -> bool:
        """Check if there's an active position.
        
        Returns:
            True if position is open
        """
        return (
            self.active_position is not None and 
            self.active_position.get("status") == "OPEN"
        )
    
    def get_position_info(self) -> Optional[Dict]:
        """Get current position information.
        
        Returns:
            Position dictionary or None
        """
        return self.active_position
    
    def get_unrealized_pnl(self, current_price: float) -> float:
        """Calculate unrealized PnL.
        
        Args:
            current_price: Current market price
            
        Returns:
            Unrealized PnL
        """
        if not self.active_position or self.active_position["status"] != "OPEN":
            return 0.0
        
        pos = self.active_position
        
        return calculate_pnl(
            side=pos["side"],
            entry_price=pos["entry_price"],
            exit_price=current_price,
            position_size=pos["quantity"],
            leverage=self.leverage
        )
