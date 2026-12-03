from .config import MIN_SAMPLES,TP_ATR,SL_ATR
VERSION="1.0.0"
WEIGHTS={"trend":1.5,"momentum":1.5,"derivatives_position":0.75,"aggressive_flow":1.25,"sentiment_positioning":0.75,"order_book":0.5}
def score(d):return sum(w*max(-1,min(1,d.get(k,{}).get("score",0))) for k,w in WEIGHTS.items())
def calibrate(trades,h,d):
 t=[x for x in trades.values() if x.get("horizon")==h and x.get("direction")==d and x.get("status")=="CLOSED" and x.get("outcome") in ("WIN","LOSS","EXPIRED")];n=len(t)
 if n<MIN_SAMPLES:return {"n":n,"ready":False,"tp":None,"sl":None,"expired":None}
 return {"n":n,"ready":True,"tp":sum(x["outcome"]=="WIN" for x in t)/n,"sl":sum(x["outcome"]=="LOSS" for x in t)/n,"expired":sum(x["outcome"]=="EXPIRED" for x in t)/n}
def predict(d,h,state,now):
 s=score(d);direction="LONG" if s>=2.5 else "SHORT" if s<=-2.5 else "WAIT";a=d["volatility_risk"]["atr14"];p=d["meta"]["close"];cal=calibrate(state["trades"],h,direction) if direction!="WAIT" else {"n":0,"ready":False,"tp":None,"sl":None,"expired":None};ready=bool(a and a>0 and cal["ready"]);direction=direction if ready else "WAIT"
 tp=p+TP_ATR*a if direction=="LONG" else p-TP_ATR*a if direction=="SHORT" else None;sl=p-SL_ATR*a if direction=="LONG" else p+SL_ATR*a if direction=="SHORT" else None
 return {"prediction_id":f"{h}-{now}-{direction}","horizon":h,"created_at_ms":now,"direction":direction,"entry_price":p,"atr":a,"take_profit":tp,"stop_loss":sl,"probability_tp":cal["tp"] if ready else None,"probability_sl":cal["sl"] if ready else None,"probability_expired":cal["expired"] if ready else None,"samples":cal["n"],"strategy_version":VERSION,"dimensions":d,"status":"READY" if ready else "WAIT_CALIBRATION","reason":"校准样本不足或方向分数未达门槛" if not ready else "达到校准门槛"}
