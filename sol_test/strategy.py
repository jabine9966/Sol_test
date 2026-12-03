from .config import MIN_SAMPLES,TP_ATR,SL_ATR
BASE_WEIGHTS={"trend":1.5,"momentum":1.5,"derivatives_position":0.75,"aggressive_flow":1.25,"sentiment_positioning":0.75,"order_book":0.5}
# Separate registries allow the two horizons to evolve and roll back independently.
HORIZON_MODELS={
 "2h":{"version":"1.0.0","threshold":2.5,"weights":dict(BASE_WEIGHTS)},
 "4h":{"version":"1.0.0","threshold":2.5,"weights":dict(BASE_WEIGHTS)}
}
def score(d,h):
 weights=HORIZON_MODELS[h]["weights"]
 return sum(w*max(-1,min(1,d.get(k,{}).get("score",0))) for k,w in weights.items())
def calibrate(trades,h,d):
 t=[x for x in trades.values() if x.get("horizon")==h and x.get("direction")==d and x.get("status")=="CLOSED" and x.get("outcome") in ("WIN","LOSS","EXPIRED")]
 n=len(t)
 if n<MIN_SAMPLES:return {"n":n,"ready":False,"tp":None,"sl":None,"expired":None}
 return {"n":n,"ready":True,"tp":sum(x["outcome"]=="WIN" for x in t)/n,"sl":sum(x["outcome"]=="LOSS" for x in t)/n,"expired":sum(x["outcome"]=="EXPIRED" for x in t)/n}
def predict(d,h,state,now):
 model=HORIZON_MODELS[h];s=score(d,h);threshold=model["threshold"]
 direction="LONG" if s>=threshold else "SHORT" if s<=-threshold else "WAIT"
 a=d.get("atr_by_horizon",{}).get(h) or d["volatility_risk"]["atr14"];p=d["meta"]["close"]
 cal=calibrate(state["trades"],h,direction) if direction!="WAIT" else {"n":0,"ready":False,"tp":None,"sl":None,"expired":None}
 ready=bool(direction!="WAIT" and a and a>0)
 tp=p+TP_ATR*a if direction=="LONG" and ready else p-TP_ATR*a if direction=="SHORT" and ready else None
 sl=p-SL_ATR*a if direction=="LONG" and ready else p+SL_ATR*a if direction=="SHORT" and ready else None
 return {"prediction_id":f"{h}-{now}-{direction}","horizon":h,"created_at_ms":now,"direction":direction,"entry_price":p,"atr":a,"take_profit":tp,"stop_loss":sl,"probability_tp":cal["tp"],"probability_sl":cal["sl"],"probability_expired":cal["expired"],"samples":cal["n"],"strategy_version":model["version"],"dimensions":d,"score":s,"status":"READY" if ready else "WAIT","reason":"方向评分未达门槛或ATR不可用" if not ready else ("校准样本不足，先积累模拟样本" if not cal["ready"] else "已达到历史概率校准门槛")}
