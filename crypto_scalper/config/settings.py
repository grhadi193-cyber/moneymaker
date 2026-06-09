"""Configuration loader and settings management."""

import os
import yaml
from pathlib import Path
from typing import Any, Dict, Optional
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class Config:
    """Centralized configuration manager."""

    def __init__(self, config_path: Optional[str] = None):
        """Initialize configuration.
        
        Args:
            config_path: Path to YAML config file. Uses default if not provided.
        """
        if config_path is None:
            config_path = Path(__file__).parent / "default_config.yaml"
        
        self.config_path = Path(config_path)
        self._config: Dict[str, Any] = {}
        self._load_config()
        self._override_with_env()

    def _load_config(self) -> None:
        """Load configuration from YAML file."""
        if not self.config_path.exists():
            raise FileNotFoundError(f"Config file not found: {self.config_path}")
        
        with open(self.config_path, 'r') as f:
            self._config = yaml.safe_load(f)

    def _override_with_env(self) -> None:
        """Override config values with environment variables."""
        # Trading mode
        if os.getenv("TRADING_MODE"):
            self._config["trading"]["mode"] = os.getenv("TRADING_MODE")
        
        # Symbol
        if os.getenv("SYMBOL"):
            self._config["trading"]["symbol"] = os.getenv("SYMBOL")
        
        # Leverage
        if os.getenv("LEVERAGE"):
            self._config["trading"]["leverage"] = int(os.getenv("LEVERAGE"))
        
        # Risk parameters
        if os.getenv("BASE_RISK_PERCENT"):
            self._config["risk"]["base_risk_percent"] = float(os.getenv("BASE_RISK_PERCENT"))
        
        if os.getenv("MAX_DAILY_LOSS_PERCENT"):
            self._config["risk"]["max_daily_loss_percent"] = float(os.getenv("MAX_DAILY_LOSS_PERCENT"))
        
        if os.getenv("MAX_TRADES_PER_DAY"):
            self._config["trading"]["max_trades_per_day"] = int(os.getenv("MAX_TRADES_PER_DAY"))
        
        # WEEX API credentials
        if os.getenv("WEEX_API_KEY"):
            self._config["weex"]["api_key"] = os.getenv("WEEX_API_KEY")
        if os.getenv("WEEX_API_SECRET"):
            self._config["weex"]["api_secret"] = os.getenv("WEEX_API_SECRET")
        if os.getenv("WEEX_API_PASSPHRASE"):
            self._config["weex"]["api_passphrase"] = os.getenv("WEEX_API_PASSPHRASE")
        if os.getenv("WEEX_BASE_URL"):
            self._config["weex"]["base_url"] = os.getenv("WEEX_BASE_URL")
        
        # NVIDIA Kimi API
        if os.getenv("NVIDIA_API_KEY"):
            self._config["kimi"]["api_key"] = os.getenv("NVIDIA_API_KEY")
        if os.getenv("NVIDIA_BASE_URL"):
            self._config["kimi"]["base_url"] = os.getenv("NVIDIA_BASE_URL")
        if os.getenv("KIMI_MODEL"):
            self._config["kimi"]["model"] = os.getenv("KIMI_MODEL")
        
        # Logging
        if os.getenv("LOG_LEVEL"):
            self._config["logging"]["level"] = os.getenv("LOG_LEVEL")
        if os.getenv("LOG_FILE"):
            self._config["logging"]["file"] = os.getenv("LOG_FILE")

    def get(self, *keys: str, default: Any = None) -> Any:
        """Get nested configuration value.
        
        Args:
            *keys: Nested keys to traverse (e.g., "trading", "mode")
            default: Default value if key not found
            
        Returns:
            Configuration value or default
        """
        value = self._config
        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return default
        return value

    def get_trading_mode(self) -> str:
        """Get current trading mode (demo/mainnet)."""
        return self._config["trading"]["mode"]

    def get_symbol(self) -> str:
        """Get trading symbol."""
        return self._config["trading"]["symbol"]

    def get_weex_base_url(self) -> str:
        """Get WEEX API base URL based on mode."""
        mode = self.get_trading_mode()
        if mode == "mainnet":
            return self._config["weex"].get("base_url", self._config["weex"]["mainnet_base_url"])
        return self._config["weex"].get("base_url", self._config["weex"]["demo_base_url"])

    def get_weex_credentials(self) -> Dict[str, str]:
        """Get WEEX API credentials."""
        return {
            "api_key": self._config["weex"].get("api_key", ""),
            "api_secret": self._config["weex"].get("api_secret", ""),
            "api_passphrase": self._config["weex"].get("api_passphrase", ""),
        }

    def get_kimi_config(self) -> Dict[str, Any]:
        """Get Kimi AI configuration."""
        return {
            "enabled": self._config["kimi"]["enabled"],
            "api_key": self._config["kimi"].get("api_key", ""),
            "base_url": self._config["kimi"]["base_url"],
            "model": self._config["kimi"]["model"],
            "timeout_seconds": self._config["kimi"]["timeout_seconds"],
            "max_retries": self._config["kimi"]["max_retries"],
            "prompt_template": self._config["kimi"]["prompt_template"],
        }

    def get_risk_config(self) -> Dict[str, Any]:
        """Get risk management configuration."""
        return self._config["risk"]

    def get_indicator_config(self) -> Dict[str, Any]:
        """Get indicator configuration."""
        return self._config["indicators"]

    def get_filter_config(self) -> Dict[str, Any]:
        """Get entry filter configuration."""
        return self._config["filters"]

    def get_exit_config(self) -> Dict[str, Any]:
        """Get exit rule configuration."""
        return self._config["exit"]

    def get_logging_config(self) -> Dict[str, Any]:
        """Get logging configuration."""
        return self._config["logging"]

    def get_backtest_config(self) -> Dict[str, Any]:
        """Get backtesting configuration."""
        return self._config["backtest"]

    def to_dict(self) -> Dict[str, Any]:
        """Return full configuration as dictionary."""
        return self._config.copy()


# Global configuration instance
_global_config: Optional[Config] = None


def load_config(config_path: Optional[str] = None) -> Config:
    """Load and return global configuration.
    
    Args:
        config_path: Optional path to custom config file
        
    Returns:
        Config instance
    """
    global _global_config
    _global_config = Config(config_path)
    return _global_config


def get_config() -> Config:
    """Get the global configuration instance.
    
    Returns:
        Config instance
        
    Raises:
        RuntimeError: If config not loaded
    """
    if _global_config is None:
        raise RuntimeError("Configuration not loaded. Call load_config() first.")
    return _global_config
