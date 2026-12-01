"""RSI(14) trend-following strategy signals on confirmed 15-minute bars."""
from sol_test.rsi_trend import create_plugin

def create_plugin():
    return __import__("sol_test.rsi_trend", fromlist=["create_plugin"]).create_plugin("15m")
