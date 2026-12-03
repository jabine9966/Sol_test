from .config import FEE_SLIPPAGE
def open_trade(p):
 if p["status"]!="READY":return None
 return {"trade_id":p["prediction_id"],"prediction_id":p["prediction_id"],"horizon":p["horizon"],"direction":p["direction"],"created_at_ms":p["created_at_ms"],"entry_price":p["entry_price"],"take_profit":p["take_profit"],"stop_loss":p["stop_loss"],"atr":p["atr"],"probability_tp":p["probability_tp"],"strategy_version":p["strategy_version"],"status":"OPEN","outcome":None,"net_pnl_pct":None}
def validate(state,cs_by_h,now):
 for t in state["trades"].values():
  if t["status"]!="OPEN":continue
  limit={"2h":120,"4h":240}[t["horizon"]]
  for c in cs_by_h.get(t["horizon"],[]):
   if c.ts<=t["created_at_ms"] or not c.confirm:continue
   if t["direction"]=="LONG":tp=c.high>=t["take_profit"];sl=c.low<=t["stop_loss"]
   else:tp=c.low<=t["take_profit"];sl=c.high>=t["stop_loss"]
   if tp and sl:t.update(status="CLOSED",outcome="AMBIGUOUS",exit_at_ms=c.ts);break
   if tp or sl:
    px=t["take_profit"] if tp else t["stop_loss"];gross=(px/t["entry_price"]-1)*(1 if t["direction"]=="LONG" else -1)
    t.update(status="CLOSED",outcome="WIN" if tp else "LOSS",exit_at_ms=c.ts,exit_price=px,net_pnl_pct=gross-FEE_SLIPPAGE);break
  if t["status"]=="OPEN" and now>t["created_at_ms"]+limit*60000:
   t.update(status="CLOSED",outcome="EXPIRED",exit_at_ms=now,exit_price=None,net_pnl_pct=None)
