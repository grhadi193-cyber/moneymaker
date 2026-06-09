"""Helper utility functions."""

import hashlib
import hmac
import time
from datetime import datetime, timezone
from typing import Optional


def format_timestamp(dt: Optional[datetime] = None) -> str:
    """Format datetime as ISO string.
    
    Args:
        dt: Datetime to format. Uses current time if None.
        
    Returns:
        ISO formatted timestamp string
    """
    if dt is None:
        dt = datetime.now(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def calculate_pnl(
    side: str,
    entry_price: float,
    exit_price: float,
    position_size: float,
    leverage: int = 1
) -> float:
    """Calculate profit/loss for a trade.
    
    Args:
        side: LONG or SHORT
        entry_price: Entry price
        exit_price: Exit price
        position_size: Position size in base currency
        leverage: Leverage multiplier
        
    Returns:
        PnL in quote currency (positive = profit, negative = loss)
    """
    if side.upper() == "LONG":
        pnl = (exit_price - entry_price) * position_size
    else:  # SHORT
        pnl = (entry_price - exit_price) * position_size
    
    return pnl * leverage


def round_to_tick(value: float, tick_size: float) -> float:
    """Round price to exchange tick size.
    
    Args:
        value: Price to round
        tick_size: Minimum price increment
        
    Returns:
        Rounded price
    """
    return round(value / tick_size) * tick_size


def generate_weex_signature(
    method: str,
    path: str,
    timestamp: str,
    body: str,
    secret: str
) -> str:
    """Generate WEEX API request signature.
    
    Args:
        method: HTTP method (GET, POST, etc.)
        path: Request path (e.g., /capi/v3/sim/order)
        timestamp: Request timestamp
        body: Request body (empty string for GET)
        secret: API secret key
        
    Returns:
        Base64-encoded HMAC SHA256 signature
    """
    # Construct prehash string
    prehash = f"{method}{path}{timestamp}{body}"
    
    # Generate HMAC SHA256
    signature = hmac.new(
        secret.encode('utf-8'),
        prehash.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    
    return signature


def get_access_timestamp() -> str:
    """Get current timestamp in milliseconds for WEEX API.
    
    Returns:
        Timestamp string in milliseconds
    """
    return str(int(time.time() * 1000))


def retry_with_backoff(
    func,
    max_retries: int = 3,
    base_delay_ms: int = 100,
    exceptions: tuple = (Exception,)
):
    """Retry a function with exponential backoff.
    
    Args:
        func: Function to retry
        max_retries: Maximum number of retries
        base_delay_ms: Base delay in milliseconds
        exceptions: Tuple of exceptions to catch
        
    Returns:
        Decorator function
        
    Usage:
        @retry_with_backoff(max_retries=3)
        def api_call():
            ...
    """
    import time
    from functools import wraps
    
    @wraps(func)
    def wrapper(*args, **kwargs):
        last_exception = None
        
        for attempt in range(max_retries + 1):
            try:
                return func(*args, **kwargs)
            except exceptions as e:
                last_exception = e
                
                if attempt < max_retries:
                    # Exponential backoff with jitter
                    delay = (base_delay_ms * (2 ** attempt)) / 1000.0
                    time.sleep(delay)
                else:
                    # All retries exhausted
                    raise last_exception
        
        return None
    
    return wrapper


def parse_timeframe(tf: str) -> int:
    """Parse timeframe string to minutes.
    
    Args:
        tf: Timeframe string (e.g., "1m", "3m", "1h", "1d")
        
    Returns:
        Number of minutes
    """
    tf = tf.lower().strip()
    
    if tf.endswith('m'):
        return int(tf[:-1])
    elif tf.endswith('h'):
        return int(tf[:-1]) * 60
    elif tf.endswith('d'):
        return int(tf[:-1]) * 24 * 60
    else:
        raise ValueError(f"Invalid timeframe: {tf}")


def iso_to_timestamp(iso_string: str) -> int:
    """Convert ISO timestamp to Unix timestamp in milliseconds.
    
    Args:
        iso_string: ISO formatted timestamp string
        
    Returns:
        Unix timestamp in milliseconds
    """
    # Handle various ISO formats
    if iso_string.endswith('Z'):
        iso_string = iso_string[:-1] + '+00:00'
    
    dt = datetime.fromisoformat(iso_string.replace('Z', '+00:00'))
    return int(dt.timestamp() * 1000)
