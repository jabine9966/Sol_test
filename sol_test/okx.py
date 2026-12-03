import json,random,time,urllib.parse,urllib.request
from collections import defaultdict
from .config import BASE,INST,PACE
class DataUnavailable(RuntimeError): pass
class OKX:
 def __init__(self): self.last=defaultdict(float); self.cooldown=0
 def get(self,key,path,params):
  if time.time()<self.cooldown: raise DataUnavailable("OKX circuit breaker active")
  delay=PACE[key]-(time.time()-self.last[key])
  if delay>0: time.sleep(delay)
  url=BASE+path+"?"+urllib.parse.urlencode(params); err=None
  for n in range(3):
   try:
    req=urllib.request.Request(url,headers={"User-Agent":"SolTestResearch/1.2"})
    with urllib.request.urlopen(req,timeout=12) as r: data=json.loads(r.read())
    self.last[key]=time.time()
    if data.get("code")!="0": raise DataUnavailable(data.get("msg","OKX error"))
    return data.get("data",[])
   except Exception as e:
    err=e
    if getattr(e,"code",None)==429: self.cooldown=time.time()+30*(2**n)+random.uniform(1,5)
    if isinstance(e,DataUnavailable): raise
    time.sleep(min(20,2**n)+random.random())
  raise DataUnavailable(f"{key}: {err}")
 def candles(self,bar,limit=120):
  from .models import Candle
  raw=self.get("candles","/api/v5/market/candles",{"instId":INST,"bar":bar,"limit":str(min(limit,300))})
  return [Candle(int(x[0]),*map(float,x[1:7]),x[8]=="1") for x in reversed(raw)]
 def derivatives(self):
  return {"open_interest":self.get("open-interest","/api/v5/public/open-interest",{"instType":"SWAP","instId":INST}),"funding":self.get("funding","/api/v5/public/funding-rate",{"instId":INST}),"mark":self.get("mark","/api/v5/public/mark-price",{"instType":"SWAP","instId":INST}),"book":self.get("book","/api/v5/market/books",{"instId":INST,"sz":"20"}),"taker":self.get("taker","/api/v5/rubik/stat/taker-volume",{"ccy":"SOL","instType":"CONTRACTS","period":"5m"}),"ratio":self.get("ratio","/api/v5/rubik/stat/contracts/long-short-account-ratio",{"ccy":"SOL","period":"5m"}),"ticker":self.get("ticker","/api/v5/market/ticker",{"instId":INST})}
