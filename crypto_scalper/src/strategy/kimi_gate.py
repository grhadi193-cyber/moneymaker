"""Kimi AI gate for regime classification."""

import time
from typing import Dict, Optional
import requests
from src.utils.logger import get_logger


logger = get_logger(__name__)


class KimiGate:
    """
    AI validation gate using Kimi K2.6 via NVIDIA API.
    
    Kimi acts as a regime classifier, not a direct signal generator.
    It can veto trades but never initiate them.
    """
    
    def __init__(self, config: Dict):
        """Initialize Kimi gate.
        
        Args:
            config: Kimi configuration dictionary
        """
        self.enabled = config["enabled"]
        self.api_key = config["api_key"]
        self.base_url = config["base_url"].rstrip('/')
        self.model = config["model"]
        self.timeout = config["timeout_seconds"]
        self.max_retries = config["max_retries"]
        self.prompt_template = config["prompt_template"]
        
        if not self.api_key:
            logger.warning("Kimi API key not set. Gate will be disabled.")
            self.enabled = False
    
    def _build_prompt(
        self,
        symbol: str,
        price: float,
        ema9_3m: float,
        ema21_3m: float,
        rsi: float,
        atr: float,
        atr_percent: float,
        volume: float,
        avg_volume: float,
        recent_pnl: str
    ) -> str:
        """Build prompt for Kimi.
        
        Args:
            symbol: Trading pair
            price: Current price
            ema9_3m: 3m EMA(9)
            ema21_3m: 3m EMA(21)
            rsi: 1m RSI
            atr: ATR value
            atr_percent: ATR as percentage
            volume: Current volume
            avg_volume: Average volume
            recent_pnl: Recent PnL summary
            
        Returns:
            Formatted prompt string
        """
        return self.prompt_template.format(
            symbol=symbol,
            price=price,
            ema9_3m=ema9_3m,
            ema21_3m=ema21_3m,
            rsi=rsi,
            atr=atr,
            atr_percent=atr_percent,
            volume=volume,
            avg_volume=avg_volume,
            recent_pnl=recent_pnl
        )
    
    def _call_api(self, prompt: str) -> Optional[str]:
        """Call Kimi API.
        
        Args:
            prompt: Prompt to send
            
        Returns:
            Response text or None on failure
        """
        url = f"{self.base_url}/chat/completions"
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }
        
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a crypto trading regime classifier. Be concise and decisive."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "temperature": 0.1,  # Low temperature for deterministic output
            "max_tokens": 10,
            "stream": False
        }
        
        try:
            response = requests.post(
                url,
                headers=headers,
                json=payload,
                timeout=self.timeout
            )
            response.raise_for_status()
            
            data = response.json()
            
            if "choices" not in data or len(data["choices"]) == 0:
                logger.error("No choices in Kimi response")
                return None
            
            content = data["choices"][0]["message"]["content"]
            return content.strip().upper()
            
        except requests.exceptions.Timeout:
            logger.error(f"Kimi API timeout after {self.timeout}s")
            return None
        except requests.exceptions.RequestException as e:
            logger.error(f"Kimi API error: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected Kimi error: {e}")
            return None
    
    def classify_regime(
        self,
        symbol: str,
        price: float,
        ema9_3m: float,
        ema21_3m: float,
        rsi: float,
        atr: float,
        atr_percent: float,
        volume: float,
        avg_volume: float,
        recent_pnl: str = "N/A"
    ) -> Optional[str]:
        """
        Get regime classification from Kimi.
        
        Args:
            symbol: Trading pair
            price: Current price
            ema9_3m: 3m EMA(9)
            ema21_3m: 3m EMA(21)
            rsi: 1m RSI
            atr: ATR value
            atr_percent: ATR as percentage
            volume: Current volume
            avg_volume: Average volume
            recent_pnl: Recent PnL summary
            
        Returns:
            'LONG', 'SHORT', 'NO_TRADE', or None on error
        """
        if not self.enabled:
            logger.debug("Kimi gate disabled, bypassing")
            return None  # None means bypass, not NO_TRADE
        
        prompt = self._build_prompt(
            symbol=symbol,
            price=price,
            ema9_3m=ema9_3m,
            ema21_3m=ema21_3m,
            rsi=rsi,
            atr=atr,
            atr_percent=atr_percent,
            volume=volume,
            avg_volume=avg_volume,
            recent_pnl=recent_pnl
        )
        
        logger.debug(f"Sending prompt to Kimi: {prompt[:200]}...")
        
        # Retry logic
        last_response = None
        for attempt in range(self.max_retries):
            response = self._call_api(prompt)
            
            if response is not None:
                last_response = response
                
                # Validate response
                if response in ['LONG', 'SHORT', 'NO_TRADE']:
                    logger.info(f"Kimi regime classification: {response}")
                    return response
                else:
                    logger.warning(f"Invalid Kimi response: {response}")
                    # Try again
                    time.sleep(0.5)
            else:
                logger.warning(f"Kimi API call failed (attempt {attempt + 1}/{self.max_retries})")
                if attempt < self.max_retries - 1:
                    time.sleep(1.0)
        
        # All retries failed
        if last_response:
            logger.warning(f"Using potentially invalid Kimi response: {last_response}")
            return last_response
        
        logger.error("Kimi gate failed after all retries, defaulting to bypass")
        return None  # Bypass on complete failure
    
    def validate_signal(
        self,
        raw_signal: Optional[str],
        kimi_regime: Optional[str]
    ) -> bool:
        """
        Validate if raw signal aligns with Kimi's regime classification.
        
        Args:
            raw_signal: Signal from strategy engine ('LONG', 'SHORT', or None)
            kimi_regime: Regime from Kimi ('LONG', 'SHORT', 'NO_TRADE', or None)
            
        Returns:
            True if signal is validated, False if vetoed
        """
        # If Kimi is disabled or failed, allow the signal
        if kimi_regime is None:
            logger.debug("Kimi bypass - allowing signal")
            return True
        
        # If no raw signal, nothing to validate
        if raw_signal is None:
            return False
        
        # Kimi says NO_TRADE - veto everything
        if kimi_regime == 'NO_TRADE':
            logger.info(f"Kimi veto: NO_TRADE regime detected")
            return False
        
        # Check alignment
        if raw_signal == kimi_regime:
            logger.info(f"Kimi confirmed: {raw_signal} signal aligned with {kimi_regime} regime")
            return True
        
        # Mismatch - Kimi disagrees with signal
        logger.warning(
            f"Kimi disagreement: Signal={raw_signal}, Regime={kimi_regime} - VETO"
        )
        return False
    
    def get_summary_for_kimi(
        self,
        df_1m: Dict,
        df_3m: Dict,
        price: float,
        symbol: str,
        recent_pnl: str
    ) -> Dict:
        """Prepare market summary for Kimi.
        
        Args:
            df_1m: 1m indicator values
            df_3m: 3m indicator values
            price: Current price
            symbol: Trading pair
            recent_pnl: Recent PnL summary
            
        Returns:
            Dictionary with all data needed for Kimi
        """
        atr = df_1m.get("atr", 0)
        atr_percent = (atr / price * 100) if price > 0 else 0
        
        return {
            "symbol": symbol,
            "price": price,
            "ema9_3m": df_3m.get("ema_fast", 0),
            "ema21_3m": df_3m.get("ema_slow", 0),
            "rsi": df_1m.get("rsi", 0),
            "atr": atr,
            "atr_percent": atr_percent,
            "volume": df_1m.get("volume", 0),
            "avg_volume": df_1m.get("volume_ma", 0),
            "recent_pnl": recent_pnl
        }
