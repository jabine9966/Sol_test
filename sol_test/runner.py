import time
from datetime import datetime,timezone,timedelta
from .config import TFS,HORIZONS,REPORT
from .okx import OKX,DataUnavailable
from .analysis import analyze
from .strategy import predict
from .simulation import open_trade,validate
from .persistence import load,save
def main():
 state=load();now=int(time.time()*1000);api=OKX();cs={}
 try:
  for tf in TFS:cs[tf]=api.candles(tf,100)
  d=api.derivatives();closed=[c for c in cs["15m"] if c.confirm]
  if len(closed)<70 or now-closed[-1].ts>30*60*1000:raise DataUnavailable("15m confirmed candle data insufficient or stale")
  if any(not d.get(k) for k in ("open_interest","funding","mark","book","taker","ratio")):raise DataUnavailable("required derivative feed missing")
  dims=analyze(cs["15m"],d)
  try:validate(state,{"2h":api.candles("5m",60),"4h":api.candles("5m",60)},now)
  except DataUnavailable:pass
  preds=[]
  for h in HORIZONS:
   p=predict(dims,h,state,now);preds.append(p);state["predictions"].append(p);t=open_trade(p)
   if t and not any(x["horizon"]==h and x["status"]=="OPEN" for x in state["trades"].values()):state["trades"][t["trade_id"]]=t
  quality={"ok":True,"message":"OKX candles and derivatives passed completeness checks"};state["data_quality"]=quality;state["last_successful_run_ms"]=now
  render(state,preds,dims,quality,now);save(state)
 except Exception as e:
  quality={"ok":False,"message":str(e)};state["data_quality"]=quality
  preds=[{"horizon":h,"direction":"BLOCK","entry_price":0,"take_profit":None,"stop_loss":None,"probability_tp":None,"samples":0,"reason":"数据异常，阻断新交易"} for h in HORIZONS]
  render(state,preds,{},quality,now);save(state);raise
def render(s,ps,d,q,now):
 dt=datetime.fromtimestamp(now/1000,timezone.utc)+timedelta(hours=8)
 L=["# SOL 永续合约多维度预测与模拟交易报告","",f"> 更新时间（北京时间）：{dt:%Y-%m-%d %H:%M:%S} · OKX SOL-USDT-SWAP · 模拟模式","","## 1. 最新预测与交易指令","","| 周期 | 方向 | 入场参考价 | 止盈 | 止损 | TP概率 | 样本 | 说明 |","|---|---|---:|---:|---:|---:|---:|---|"]
 for p in ps:
  if p["take_profit"]:L.append(f'| {p["horizon"]} | **{p["direction"]}** | {p["entry_price"]:.2f} | {p["take_profit"]:.2f} | {p["stop_loss"]:.2f} | {p["probability_tp"]:.1%} | {p["samples"]} | {p["reason"]} |')
  else:L.append(f'| {p["horizon"]} | **{p["direction"]}** | {p["entry_price"]:.2f} | — | — | 样本不足 | {p["samples"]} | {p["reason"]} |')
 L += ["","## 2. 六维市场分析","","| 维度 | 分值 | 关键数据 |","|---|---:|---|"]
 for k,v in d.items():
  if isinstance(v,dict):L.append(f'| {k} | {v.get("score","—")} | {str(v)[:160]} |')
 L += ["","## 3. 模拟交易账本","","| 周期 | 方向 | 入场 | TP | SL | 状态/结果 | 策略版本 |","|---|---|---:|---:|---:|---|---|"]
 for t in list(s["trades"].values())[-30:]:L.append(f'| {t["horizon"]} | {t["direction"]} | {t["entry_price"]:.2f} | {t["take_profit"]:.2f} | {t["stop_loss"]:.2f} | {t.get("outcome") or t["status"]} | {t["strategy_version"]} |')
 if not s["trades"]:L.append("| — | — | — | — | — | 暂无模拟交易 | — |")
 L += ["","## 4. 策略版本与优化审计","","- 当前策略：六维度加权共识，版本 1.0.0。","- 自动优化：AUTO；候选必须通过样本量、样本外、净收益、回撤、盈亏比和校准误差门槛。未满足条件时保留现行版本。","- 本次策略变更：无策略变更。","- ATR TP/SL 初始系数尚未完成样本外验证，不代表最优参数。","","## 5. 数据质量与系统状态","",f'- 状态：{"正常" if q["ok"] else "BLOCK：禁止新交易指令"}',f'- 说明：{q["message"]}',"- 仅使用OKX公共数据；无API Key；无真实下单功能。","- 自动运行：北京时间每小时 :01、:16、:31、:46。","- 2h/4h独立校准；5m验证；同根K线同时触及TP/SL标记歧义。","- 历史预测与模拟交易保存在 state/system_state.json。","- 本次策略优化：无策略变更。"]
 tmp=REPORT.with_suffix(".tmp");tmp.write_text("\n".join(L)+"\n",encoding="utf-8");tmp.replace(REPORT)
