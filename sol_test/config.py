from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/"state/system_state.json"
REPORT=ROOT/"README.md"
BASE="https://www.okx.com"
INST="SOL-USDT-SWAP"
TFS=("5m","15m","30m","1H","2H","4H")
HORIZONS={"2h":120,"4h":240}
MIN_SAMPLES=30
TP_ATR=1.8
SL_ATR=1.2
FEE_SLIPPAGE=0.0016
PACE={"candles":1.25,"open-interest":2.5,"funding":2.5,"mark":2.5,"book":2.5,"taker":3.0,"ratio":3.0,"ticker":2.5}
