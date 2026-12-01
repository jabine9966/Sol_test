"""RSI(14) trend-following strategy signals on confirmed 30-minute bars."""
from sol_test.rsi_trend import create_plugin as _factory

def create_plugin():
    return _factory("30m")
