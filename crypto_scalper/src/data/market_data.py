"""Market data fetching and caching."""

import time
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timezone
import pandas as pd
import requests
from src.utils.logger import get_logger
from src.utils.helpers import parse_timeframe


logger = get_logger(__name__)


class MarketDataCache:
    """In-memory cache for market data with automatic expiration."""
    
    def __init__(self, ttl_seconds: int = 60):
        """Initialize cache.
        
        Args:
            ttl_seconds: Time-to-live for cached data
        """
        self._cache: Dict[str, Tuple[pd.DataFrame, float]] = {}
        self._ttl = ttl_seconds
    
    def get(self, key: str) -> Optional[pd.DataFrame]:
        """Get cached data if not expired.
        
        Args:
            key: Cache key (e.g., "BTCUSDT_1m")
            
        Returns:
            DataFrame or None if expired/missing
        """
        if key in self._cache:
            df, timestamp = self._cache[key]
            if time.time() - timestamp < self._ttl:
                return df
            else:
                del self._cache[key]
        return None
    
    def set(self, key: str, df: pd.DataFrame) -> None:
        """Store data in cache.
        
        Args:
            key: Cache key
            df: DataFrame to cache
        """
        self._cache[key] = (df, time.time())
    
    def clear(self) -> None:
        """Clear all cached data."""
        self._cache.clear()


class MarketDataFetcher:
    """Fetches OHLCV data from WEEX API."""
    
    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        api_secret: str = "",
        api_passphrase: str = ""
    ):
        """Initialize fetcher.
        
        Args:
            base_url: WEEX API base URL
            api_key: API key (optional for public endpoints)
            api_secret: API secret
            api_passphrase: API passphrase
        """
        self.base_url = base_url.rstrip('/')
        self.api_key = api_key
        self.api_secret = api_secret
        self.api_passphrase = api_passphrase
        self.session = requests.Session()
        self.cache = MarketDataCache(ttl_seconds=30)
        self._last_request_time = 0
        self._min_request_interval = 0.1  # Rate limiting
    
    def _rate_limit(self) -> None:
        """Enforce rate limiting between requests."""
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_request_interval:
            time.sleep(self._min_request_interval - elapsed)
        self._last_request_time = time.time()
    
    def _get_headers(self, method: str, path: str, body: str = "") -> Dict[str, str]:
        """Generate request headers with authentication.
        
        Args:
            method: HTTP method
            path: Request path
            body: Request body
            
        Returns:
            Headers dictionary
        """
        from src.utils.helpers import get_access_timestamp, generate_weex_signature
        
        timestamp = get_access_timestamp()
        signature = generate_weex_signature(method, path, timestamp, body, self.api_secret)
        
        headers = {
            "Content-Type": "application/json",
            "ACCESS-TIMESTAMP": timestamp,
            "ACCESS-KEY": self.api_key,
            "ACCESS-SIGN": signature,
            "ACCESS-PASSPHRASE": self.api_passphrase,
        }
        
        return headers
    
    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        limit: int = 100
    ) -> pd.DataFrame:
        """Fetch OHLCV candles from WEEX.
        
        Args:
            symbol: Trading pair (e.g., "BTCUSDT")
            timeframe: Timeframe (e.g., "1m", "3m")
            limit: Number of candles to fetch
            
        Returns:
            DataFrame with OHLCV data indexed by timestamp
        """
        cache_key = f"{symbol}_{timeframe}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            logger.debug(f"Cache hit for {cache_key}")
            return cached
        
        # Rate limit
        self._rate_limit()
        
        # Build request
        path = f"/capi/v3/sim/market/kline"
        params = {
            "symbol": symbol,
            "period": timeframe,
            "limit": limit
        }
        
        url = f"{self.base_url}{path}"
        
        try:
            response = self.session.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            if data.get("code") != 0:
                logger.error(f"API error: {data}")
                return pd.DataFrame()
            
            # Parse candles
            candles = data.get("data", [])
            if not candles:
                logger.warning(f"No candles returned for {symbol}")
                return pd.DataFrame()
            
            # Convert to DataFrame
            df = pd.DataFrame(
                candles,
                columns=["timestamp", "open", "high", "low", "close", "volume"]
            )
            
            # Convert types
            df["timestamp"] = pd.to_datetime(df["timestamp"].astype(int), unit='ms', utc=True)
            df.set_index("timestamp", inplace=True)
            
            for col in ["open", "high", "low", "close", "volume"]:
                df[col] = df[col].astype(float)
            
            # Sort by timestamp
            df.sort_index(inplace=True)
            
            # Cache result
            self.cache.set(cache_key, df)
            
            logger.debug(f"Fetched {len(df)} candles for {symbol} {timeframe}")
            return df
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch OHLCV: {e}")
            return pd.DataFrame()
    
    def fetch_ticker(self, symbol: str) -> Dict:
        """Fetch current ticker data.
        
        Args:
            symbol: Trading pair
            
        Returns:
            Ticker dictionary with bid/ask/last prices
        """
        self._rate_limit()
        
        path = f"/capi/v3/sim/market/ticker"
        params = {"symbol": symbol}
        
        url = f"{self.base_url}{path}"
        
        try:
            response = self.session.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            if data.get("code") != 0:
                logger.error(f"API error: {data}")
                return {}
            
            ticker = data.get("data", {})
            return ticker
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch ticker: {e}")
            return {}
    
    def fetch_orderbook(self, symbol: str, depth: int = 20) -> Dict:
        """Fetch order book data.
        
        Args:
            symbol: Trading pair
            depth: Order book depth
            
        Returns:
            Order book with bids and asks
        """
        self._rate_limit()
        
        path = f"/capi/v3/sim/market/orderbook"
        params = {"symbol": symbol, "limit": depth}
        
        url = f"{self.base_url}{path}"
        
        try:
            response = self.session.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            if data.get("code") != 0:
                logger.error(f"API error: {data}")
                return {"bids": [], "asks": []}
            
            orderbook = data.get("data", {})
            return orderbook
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch orderbook: {e}")
            return {"bids": [], "asks": []}
    
    def get_spread(self, symbol: str) -> float:
        """Calculate bid-ask spread percentage.
        
        Args:
            symbol: Trading pair
            
        Returns:
            Spread as percentage (e.g., 0.05 for 0.05%)
        """
        orderbook = self.fetch_orderbook(symbol, depth=5)
        
        if not orderbook.get("bids") or not orderbook.get("asks"):
            return float('inf')
        
        best_bid = float(orderbook["bids"][0][0])
        best_ask = float(orderbook["asks"][0][0])
        mid_price = (best_bid + best_ask) / 2
        
        spread = ((best_ask - best_bid) / mid_price) * 100
        return spread
    
    def get_latest_candle(self, symbol: str, timeframe: str) -> Optional[Dict]:
        """Get the most recent closed candle.
        
        Args:
            symbol: Trading pair
            timeframe: Timeframe
            
        Returns:
            Dictionary with OHLCV data or None
        """
        df = self.fetch_ohlcv(symbol, timeframe, limit=2)
        
        if df.empty or len(df) < 2:
            return None
        
        # Return second-to-last candle (last might be incomplete)
        last_closed = df.iloc[-2]
        
        return {
            "timestamp": last_closed.name,
            "open": last_closed["open"],
            "high": last_closed["high"],
            "low": last_closed["low"],
            "close": last_closed["close"],
            "volume": last_closed["volume"]
        }
