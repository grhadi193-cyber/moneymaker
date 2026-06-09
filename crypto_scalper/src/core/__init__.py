"""Core package for event loop and state management."""

from .event_loop import TradingLoop
from .state import TradingState

__all__ = ["TradingLoop", "TradingState"]
