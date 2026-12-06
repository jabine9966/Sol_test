from .indicators import sma,ema,rsi,atr,macd_hist,bollinger
def analyze(cs,d):
 cs=[c for c in cs if c.confirm]
 if len(cs)<70:raise ValueError("confirmed candle sample < 70")
 x=[c.close for c in cs];c=cs[-1];m20=sma(x,20);m60=sma(x,60);e9=ema(x,9);e21=ema(x,21);rv=rsi(x);mh=macd_hist(x);bb=bollinger(x)
 trend=1 if c.close>m20>m60 else -1 if c.close<m20<m60 else 0
 momentum=1 if rv and rv>55 and mh and mh>0 else -1 if rv and rv<45 and mh and mh<0 else 0
 oi=flow=crowd=0;fund=None
 try:
  current=float(d["open_interest"][0]["oi"]);previous=d.get("previous_oi")
  oi=current-float(previous) if previous is not None else 0
 except Exception:pass
 try:flow=1 if float(d["taker"][0][2])>float(d["taker"][0][1]) else -1
 except Exception:pass
 try:crowd=-1 if float(d["ratio"][0][1])>1.8 else 1 if float(d["ratio"][0][1])<0.55 else 0
 except Exception:pass
 try:fund=float(d["funding"][0]["fundingRate"])
 except Exception:pass
 book=d["book"][0];bids=book.get("bids",[]);asks=book.get("asks",[]);bbias=0
 try:
  b=sum(float(z[1]) for z in bids[:10]);a=sum(float(z[1]) for z in asks[:10]);bbias=1 if b>a*1.15 else -1 if a>b*1.15 else 0
 except Exception:pass
 buy=sell=ratio=None
 try:
  sell=float(d["taker"][0][1]);buy=float(d["taker"][0][2])
 except Exception:pass
 try:ratio=float(d["ratio"][0][1])
 except Exception:pass
 return {"trend":{"score":trend,"ma20":m20,"ma60":m60,"ema9":e9,"ema21":e21,"close":c.close},"momentum":{"score":momentum,"rsi14":rv,"macd_hist":mh,"bollinger":bb},"derivatives_position":{"score":1 if oi>0 else -1 if oi<0 else 0,"oi_delta":oi,"oi_previous_available":d.get("previous_oi") is not None},"aggressive_flow":{"score":flow,"buy_volume":buy,"sell_volume":sell,"order_book_score":bbias,"order_book_ts":book.get("ts")},"sentiment_positioning":{"score":crowd+(-1 if fund is not None and fund>0.0005 else 1 if fund is not None and fund< -0.0005 else 0),"funding_rate":fund,"long_short_ratio":ratio},"volatility_risk":{"atr14":atr(cs),"bollinger_width":(bb["upper"]-bb["lower"])/bb["mid"] if bb else None},"meta":{"close":c.close,"candle_ts":c.ts}}
