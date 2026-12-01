"""MA30/EMA10 crossover signals on confirmed 15-minute bars."""
from sol_test.ma30_ema10_cross import create_plugin as _factory

def create_plugin():
    return _factory("15m")
