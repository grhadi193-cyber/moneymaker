"""WEEX Futures API client with authentication."""

import time
import json
from typing import Dict, List, Optional
import requests
from src.utils.logger import get_logger
from src.utils.helpers import (
    get_access_timestamp,
    generate_weex_signature,
    retry_with_backoff
)


logger = get_logger(__name__)


class WeexClient:
    """
    WEEX Futures API client for demo and mainnet trading.
    
    Handles authentication, request signing, and error handling.
    """
    
    def __init__(
        self,
        base_url: str,
        api_key: str,
        api_secret: str,
        api_passphrase: str,
        timeout: int = 10,
        max_retries: int = 3
    ):
        """Initialize WEEX client.
        
        Args:
            base_url: API base URL
            api_key: API key
            api_secret: API secret
            api_passphrase: API passphrase
            timeout: Request timeout in seconds
            max_retries: Maximum retry attempts
        """
        self.base_url = base_url.rstrip('/')
        self.api_key = api_key
        self.api_secret = api_secret
        self.api_passphrase = api_passphrase
        self.timeout = timeout
        self.max_retries = max_retries
        
        self.session = requests.Session()
        self._last_request_time = 0
        self._min_request_interval = 0.05  # 50ms rate limit
    
    def _rate_limit(self) -> None:
        """Enforce rate limiting."""
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_request_interval:
            time.sleep(self._min_request_interval - elapsed)
        self._last_request_time = time.time()
    
    def _get_headers(self, method: str, path: str, body: str = "") -> Dict[str, str]:
        """Generate authenticated headers.
        
        Args:
            method: HTTP method
            path: Request path
            body: Request body (empty for GET)
            
        Returns:
            Headers dictionary
        """
        timestamp = get_access_timestamp()
        signature = generate_weex_signature(
            method, path, timestamp, body, self.api_secret
        )
        
        return {
            "Content-Type": "application/json",
            "ACCESS-TIMESTAMP": timestamp,
            "ACCESS-KEY": self.api_key,
            "ACCESS-SIGN": signature,
            "ACCESS-PASSPHRASE": self.api_passphrase,
        }
    
    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict] = None,
        data: Optional[Dict] = None
    ) -> Optional[Dict]:
        """Make authenticated API request.
        
        Args:
            method: HTTP method
            path: Request path
            params: Query parameters
            data: Request body
            
        Returns:
            Response data or None on failure
        """
        url = f"{self.base_url}{path}"
        
        body = json.dumps(data) if data else ""
        headers = self._get_headers(method, path, body)
        
        last_error = None
        
        for attempt in range(self.max_retries):
            try:
                self._rate_limit()
                
                response = self.session.request(
                    method=method,
                    url=url,
                    params=params,
                    data=body if body else None,
                    headers=headers,
                    timeout=self.timeout
                )
                
                response.raise_for_status()
                result = response.json()
                
                # Check WEEX-specific error codes
                if isinstance(result, dict):
                    code = result.get("code")
                    if code is not None and code != 0:
                        msg = result.get("msg", "Unknown error")
                        logger.error(f"WEEX API error: {code} - {msg}")
                        
                        # Non-retryable errors
                        if code in [400, 401, 403]:
                            raise Exception(f"WEEX error {code}: {msg}")
                        
                        return None
                
                return result
                
            except requests.exceptions.Timeout as e:
                last_error = e
                logger.warning(f"Request timeout (attempt {attempt + 1}/{self.max_retries})")
                
            except requests.exceptions.RequestException as e:
                last_error = e
                logger.error(f"Request failed: {e}")
                
                # Don't retry on auth errors
                if hasattr(e, 'response') and e.response is not None:
                    if e.response.status_code in [401, 403]:
                        raise
                
            time.sleep(0.1 * (2 ** attempt))  # Exponential backoff
        
        logger.error(f"All retries exhausted for {method} {path}")
        return None
    
    def query_balance(self) -> Optional[Dict]:
        """Query account balance.
        
        Returns:
            Balance data or None
        """
        path = "/capi/v3/sim/account/balance"
        result = self._request("GET", path)
        
        if result and "data" in result:
            return result["data"]
        
        return None
    
    def query_positions(self, symbol: Optional[str] = None) -> Optional[List[Dict]]:
        """Query open positions.
        
        Args:
            symbol: Optional symbol filter
            
        Returns:
            List of positions or None
        """
        path = "/capi/v3/sim/position/list"
        params = {"symbol": symbol} if symbol else {}
        
        result = self._request("GET", path, params=params)
        
        if result and "data" in result:
            data = result["data"]
            if isinstance(data, list):
                return data
            elif isinstance(data, dict) and "positions" in data:
                return data["positions"]
        
        return []
    
    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        price: Optional[float] = None,
        leverage: int = 1
    ) -> Optional[Dict]:
        """Place a new order.
        
        Args:
            symbol: Trading pair
            side: BUY or SELL
            order_type: MARKET or LIMIT
            quantity: Order quantity
            price: Limit price (optional for market orders)
            leverage: Leverage multiplier
            
        Returns:
            Order data or None
        """
        path = "/capi/v3/sim/order"
        
        data = {
            "symbol": symbol,
            "side": side.upper(),
            "type": order_type.upper(),
            "quantity": str(quantity),
            "leverage": leverage
        }
        
        if price is not None and order_type.upper() == "LIMIT":
            data["price"] = str(price)
        
        result = self._request("POST", path, data=data)
        
        if result:
            logger.info(
                f"Order placed: {symbol} {side} {quantity} @ {price or 'MARKET'}"
            )
            return result.get("data", {})
        
        return None
    
    def cancel_order(self, symbol: str, order_id: str) -> bool:
        """Cancel an order.
        
        Args:
            symbol: Trading pair
            order_id: Order ID to cancel
            
        Returns:
            True if successful
        """
        path = f"/capi/v3/sim/order/{order_id}"
        
        data = {"symbol": symbol}
        result = self._request("DELETE", path, data=data)
        
        if result:
            logger.info(f"Order cancelled: {order_id}")
            return True
        
        return False
    
    def query_order(self, symbol: str, order_id: str) -> Optional[Dict]:
        """Query order status.
        
        Args:
            symbol: Trading pair
            order_id: Order ID
            
        Returns:
            Order data or None
        """
        path = f"/capi/v3/sim/order/{order_id}"
        params = {"symbol": symbol}
        
        result = self._request("GET", path, params=params)
        
        if result and "data" in result:
            return result["data"]
        
        return None
    
    def query_order_history(
        self,
        symbol: str,
        limit: int = 100
    ) -> Optional[List[Dict]]:
        """Query recent order history.
        
        Args:
            symbol: Trading pair
            limit: Number of orders to retrieve
            
        Returns:
            List of orders or None
        """
        path = "/capi/v3/sim/order/history"
        params = {"symbol": symbol, "limit": limit}
        
        result = self._request("GET", path, params=params)
        
        if result and "data" in result:
            return result["data"]
        
        return []
    
    def query_fills(
        self,
        symbol: str,
        order_id: Optional[str] = None,
        limit: int = 100
    ) -> Optional[List[Dict]]:
        """Query trade fills.
        
        Args:
            symbol: Trading pair
            order_id: Optional order ID filter
            limit: Number of fills to retrieve
            
        Returns:
            List of fills or None
        """
        path = "/capi/v3/sim/order/fills"
        params = {"symbol": symbol, "limit": limit}
        
        if order_id:
            params["orderId"] = order_id
        
        result = self._request("GET", path, params=params)
        
        if result and "data" in result:
            return result["data"]
        
        return []
    
    def set_leverage(self, symbol: str, leverage: int) -> bool:
        """Set position leverage.
        
        Args:
            symbol: Trading pair
            leverage: Leverage multiplier
            
        Returns:
            True if successful
        """
        path = "/capi/v3/sim/position/leverage"
        
        data = {
            "symbol": symbol,
            "leverage": leverage
        }
        
        result = self._request("POST", path, data=data)
        
        if result:
            logger.info(f"Leverage set: {symbol} {leverage}x")
            return True
        
        return False
    
    def health_check(self) -> bool:
        """Check API connectivity.
        
        Returns:
            True if API is reachable
        """
        path = "/capi/v3/sim/common/time"
        
        try:
            result = self._request("GET", path)
            return result is not None
        except Exception:
            return False
