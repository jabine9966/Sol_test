#!/usr/bin/env python3
"""Manual SOL perpetual research: OKX source of truth, TraderSpy context, Sperax review."""
import asyncio,json,os,sys
from datetime import datetime,timezone
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client
ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/"data"; STATE=DATA/"signal_state.json"; README=ROOT/"README.md"
INST=os.getenv("OKX_INST_ID","SOL-USDT-SWAP"); NOW=datetime.now(timezone.utc)
START="<!-- SOL-REPORT:START -->"; END="<!-- SOL-REPORT:END -->"
def unpack(x):
    if hasattr(x,"model_dump"):x=x.model_dump()
    if isinstance(x,dict):
        if x.get("structuredContent") is not None:return x["structuredContent"]
        c=x.get("content")
    else:c=getattr(x,"content",None)
    if isinstance(c,list):
        vals=[]
        for v in c:
            t=v.get("text") if isinstance(v,dict) else getattr(v,"text",None)
            if t:
                try:vals.append(json.loads(t))
                except Exception:vals.append(t)
        return vals[0] if len(vals)==1 else vals
    return x
def name(t):return getattr(t,"name",None) or t.get("name")
def schema(t):return getattr(t,"inputSchema",None) or t.get("inputSchema",{}) or {}
def find(tools,n):return next((t for t in tools if name(t)==n),None)
def mkargs(t,pref):
    props=schema(t).get("properties",{}) or {}; req=schema(t).get("required",[]) or []
    a={k:v for k,v in pref.items() if k in props}
    for k in req:
        if k not in a:
            z=k.lower()
            if "instid" in z or "instrument" in z or z=="symbol":a[k]=INST
            elif z in ("bar","interval","timeframe"):a[k]="15m"
            elif z in ("limit","count","size"):a[k]=300
    return a
async def call(s,ts,n,p):
    t=find(ts,n)
    if not t:return {"_error":"tool not exposed: "+n}
    return unpack(await s.call_tool(n,mkargs(t,p)))
def walk(x):
    yield x
    if isinstance(x,dict):
        for v in x.values():yield from walk(v)
    elif isinstance(x,list):
        for v in x:yield from walk(v)
def rawrows(x):
    for v in walk(x):
        if isinstance(v,list) and v and all(isinstance(r,(list,tuple)) and len(r)>=6 for r in v[:min(3,len(v))]):
            try:
                rr=[[float(z) for z in r[:6]] for r in v if len(r)<9 or str(r[8])=="1"]
                if rr and rr[0][0]>1e11:return sorted(rr,key=lambda z:z[0])
            except Exception:pass
        if isinstance(v,list) and v and all(isinstance(r,dict) for r in v[:min(3,len(v))]):
            try:
                rr=[]
                for r in v:
                    if str(r.get("confirm","1")) not in ("1","True","true"):continue
                    ts=r.get("ts",r.get("timestamp",r.get("time")))
                    vals=[ts,r.get("open",r.get("o")),r.get("high",r.get("h")),r.get("low",r.get("l")),r.get("close",r.get("c")),r.get("vol",r.get("volume",0))]
                    rr.append([float(z) for z in vals])
                if rr and rr[0][0]>1e11:return sorted(rr,key=lambda z:z[0])
            except Exception:pass
    return []
def rows(d,k):return [{"ts":int(r[0]),"open":r[1],"high":r[2],"low":r[3],"close":r[4],"volume":r[5]} for r in rawrows(d.get(k))]
def rsi(c,n=14):
    if len(c)<n+2:return []
    ds=[c[i]-c[i-1] for i in range(1,len(c))];g=[max(x,0) for x in ds];l=[max(-x,0) for x in ds]
    ag=sum(g[:n])/n;al=sum(l[:n])/n;out=[None]*n;out.append(100 if al==0 else 100-100/(1+ag/al))
    for i in range(n,len(ds)):
        ag=(ag*(n-1)+g[i])/n;al=(al*(n-1)+l[i])/n;out.append(100 if al==0 else 100-100/(1+ag/al))
    return out
async def get_okx():
    p=StdioServerParameters(command="npx",args=["--yes","@okx_ai/okx-trade-mcp@latest","--modules","market"],env=os.environ.copy())
    async with stdio_client(p) as (rd,wr):
        async with ClientSession(rd,wr) as s:
            await s.initialize();ts=(await s.list_tools()).tools
            if not find(ts,"market_get_candles"):raise RuntimeError("OKX MCP missing market_get_candles")
            async def candles(bar,lim):
                t=find(ts,"market_get_candles")
                return unpack(await s.call_tool(name(t),mkargs(t,{"instId":INST,"bar":bar,"limit":lim})))
            jobs={"ticker":call(s,ts,"market_get_ticker",{"instId":INST}),
             "5m":candles("5m",300),"15m":candles("15m",200),"30m":candles("30m",200),"1h":candles("1H",120),
             "funding":call(s,ts,"market_get_funding_rate",{"instId":INST}),
             "oi":call(s,ts,"market_get_open_interest",{"instId":INST}),
             "orderbook":call(s,ts,"market_get_orderbook",{"instId":INST,"sz":20})}
            out={}
            for k,task in jobs.items():
                try:out[k]=await task
                except Exception as e:out[k]={"_error":f"{type(e).__name__}: {e}"}
                await asyncio.sleep(0.35)
            return out
async def remote(url,key,requests):
    h={"User-Agent":"Sol_test/1.0"}
    if key:h["Authorization"]="Bearer "+key.strip().removeprefix("Bearer ")
    async with streamablehttp_client(url,headers=h) as (rd,wr,_):
        async with ClientSession(rd,wr) as s:
            await s.initialize();ts=(await s.list_tools()).tools;out={"_tools":[name(t) for t in ts]}
            for n,a in requests:
                try:out[n]=unpack(await s.call_tool(n,a))
                except Exception as e:out[n]={"_error":f"{type(e).__name__}: {e}"}
                await asyncio.sleep(0.3)
            return out
def load():
    DATA.mkdir(exist_ok=True)
    try:return json.loads(STATE.read_text())
    except Exception:return {"signals":[],"last_run":None}
def save(s):STATE.write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding="utf-8")
def resolve(sigs,r5):
    done=[]
    for q in sigs:
        if q["status"]!="ACTIVE":continue
        deadline=q["ts"]+4*3600*1000
        for r in r5:
            if r["ts"]<q["ts"]:continue
            if r["ts"]>deadline:break
            sl=(r["low"]<=q["sl"] if q["side"]=="LONG" else r["high"]>=q["sl"])
            tp=(r["high"]>=q["tp"] if q["side"]=="LONG" else r["low"]<=q["tp"])
            if sl or tp:q.update(status="LOSS" if sl else "WIN",resolved_at=r["ts"]);done.append(q);break
        if q["status"]=="ACTIVE" and int(NOW.timestamp()*1000)>deadline:q.update(status="EXPIRED",resolved_at=deadline);done.append(q)
    return done
def generate(state,frames):
    new=[];known={x["id"] for x in state["signals"]}
    for tf,rr in frames.items():
        if len(rr)<20:continue
        v=rsi([x["close"] for x in rr])
        if len(v)<2 or v[-2] is None or v[-1] is None:continue
        b=rr[-1];mid=(b["high"]+b["low"])/2;tr=[]
        for z in (50,70):
            if v[-2]<z<=v[-1]:tr.append(("LONG",f"RSI_UP_{z}"))
        for z in (50,30):
            if v[-2]>z>=v[-1]:tr.append(("SHORT",f"RSI_DOWN_{z}"))
        for side,rule in tr:
            sid=f"RSI14-{tf}-{rule}-{b['ts']}"
            if sid in known:continue
            signal_ts=b["ts"]+(15 if tf=="15m" else 30)*60*1000
            q={"id":sid,"tf":tf,"side":side,"rule":rule,"ts":signal_ts,
             "created":datetime.fromtimestamp(signal_ts/1000,timezone.utc).isoformat(),
             "entry":round(mid,4),"tp":round(mid*(1.012 if side=="LONG" else .988),4),
             "sl":round(mid*(.975 if side=="LONG" else 1.025),4),"status":"ACTIVE"}
            state["signals"].append(q);new.append(q);known.add(sid)
    state["signals"]=state["signals"][-500:];return new
def summary(s):
    d=[x for x in s if x["status"] in ("WIN","LOSS")];w=sum(x["status"]=="WIN" for x in d)
    return len(s),sum(x["status"]=="ACTIVE" for x in s),w,len(d)-w,sum(x["status"]=="EXPIRED" for x in s),(round(w/len(d)*100,2) if d else None)
def brief(x,n=300):return json.dumps(x,ensure_ascii=False,default=str).replace("\n"," ")[:n]
def make_report(d,spy,sp,state,new,done):
    r5=rows(d,"5m");r15=rows(d,"15m");r30=rows(d,"30m");r1=rows(d,"1h");p=r15[-1]["close"] if r15 else None
    total,active,w,l,exp,wr=summary(state["signals"])
    a=["## SOL 永续研究报告","",f"- UTC运行时间：{NOW.isoformat(timespec='seconds')}",f"- 合约：{INST}；唯一策略数据源：OKX MCP；仅研究/模拟，不下单",
       f"- 最新15m收盘价：**{p:,.2f}**" if p else "- 最新15m收盘价：不可用",
       f"- K线数量：5m {len(r5)} / 15m {len(r15)} / 30m {len(r30)} / 1h {len(r1)}","","### OKX 行情及衍生品","",
       "| 项目 | 数据摘要 |","|---|---|",f"| Ticker | {brief(d.get('ticker'))} |",f"| Funding | {brief(d.get('funding'))} |",f"| OI | {brief(d.get('oi'))} |",f"| Order book | {brief(d.get('orderbook'))} |",
       "","### TraderSpy 研究与信号参考","",f"- 连接：{'成功' if spy.get('_tools') else '未连接/未授权'}；工具数：{len(spy.get('_tools',[]))}",
       f"- 技术指标：{brief(spy.get('technical_indicators',spy.get('_error','无结果')),700)}",
       f"- AI信号：{brief(spy.get('signals','无结果'),600)}",f"- 信号统计：{brief(spy.get('signal_stats','无结果'),400)}",
       f"- OKX聪明钱仓位：{brief(spy.get('okx_positions','无结果'),400)}",
       "","### Sperax 独立复核","",f"- 连接：{'成功' if sp.get('_tools') else '未连接'}；SOL 4h分析：{brief(sp.get('analysis','无结果'),900)}",
       "","### OKX策略信号","",
       "RSI(14)趋势穿越：15m/30m独立计算；多头上穿50/70，空头下穿50/30。入场参考为触发K线中点，止盈1.2%，止损2.5%。5m K线验证；同一根5m K线同时触及TP/SL时保守按止损处理。","",
       "| 周期 | 方向 | 条件 | 入场 | 止盈 | 止损 | 状态 |","|---|---|---|---:|---:|---:|---|"]
    for q in state["signals"][-20:][::-1]:a.append(f"| {q['tf']} | {q['side']} | {q['rule']} | {q['entry']:.2f} | {q['tp']:.2f} | {q['sl']:.2f} | {q['status']} |")
    if not state["signals"]:a.append("| — | — | 暂无 | — | — | — | — |")
    a += ["","### 信号效果统计","",f"- 累计 {total}；待追踪 {active}；胜 {w}；负 {l}；过期 {exp}",f"- 已结算胜率：{wr}%" if wr is not None else "- 已结算胜率：暂无已结算样本",f"- 本轮新增 {len(new)}；本轮结算 {len(done)}",
      "","### 数据质量与限制","",f"- OKX工具异常：{brief({k:v for k,v in d.items() if isinstance(v,dict) and '_error' in v},800)}",
      "- TraderSpy信号/指标可能使用其他交易所行情，只作为辅助研究，不覆盖OKX策略信号。","- Sperax用于独立市场/风险复核，不将其日线回测当作15m/30m胜率。",
      "- 本程序不提交订单；历史统计不代表未来收益。",""]
    return "\n".join(a)
async def main():
    print("Connecting OKX MCP");d=await get_okx()
    if len(rows(d,"5m"))<10 or len(rows(d,"15m"))<20 or len(rows(d,"30m"))<20:
        raise RuntimeError("OKX candle data incomplete; refusing to generate or evaluate signals")
    key=os.getenv("TRADERSPY_API_KEY","")
    try:
        spy=await remote("https://mcp.traderspy.app/mcp",key,[
          ("get_technical_indicators",{"symbol":"SOLUSDT","intervals":["15m","1h","4h"],"indicators":["ichimoku","rsi","macd","ema","adx"],"history":3}),
          ("get_signals",{"coin":"SOL","limit":10}),("get_signal_stats",{"period":"24h"}),
          ("get_positions",{"source":"okx","symbol":"SOLUSDT","status":"open","limit":10})]) if key else {"_tools":[],"_error":"TRADERSPY_API_KEY secret missing"}
    except Exception as e:
        spy={"_tools":[],"_error":str(e)}
    try:
        sp=await remote("https://chat.sperax.io/webapi/mcp/trading-copilot",None,[("analyze_coin",{"symbol":"SOL","interval":"4h"})])
    except Exception as e:
        sp={"_tools":[],"_error":str(e)}
    state=load();done=resolve(state["signals"],rows(d,"5m"))
    new=generate(state,{"15m":rows(d,"15m"),"30m":rows(d,"30m")})
    state["last_run"]=NOW.isoformat();save(state);txt=make_report(d,spy,sp,state,new,done)
    old=README.read_text(encoding="utf-8") if README.exists() else "# Sol_test\n"
    if START in old and END in old:updated=old.split(START)[0]+START+"\n"+txt+END+old.split(END,1)[1]
    else:updated=old.rstrip()+"\n\n"+START+"\n"+txt+END+"\n"
    README.write_text(updated,encoding="utf-8")
    out=ROOT/"reports";out.mkdir(exist_ok=True)
    (out/"latest-report.md").write_text(txt,encoding="utf-8")
    (out/"latest-data.json").write_text(json.dumps({"okx":d,"traderspy":spy,"sperax":sp},ensure_ascii=False,indent=2,default=str),encoding="utf-8")
    print(txt)
if __name__=="__main__":
    try:asyncio.run(main())
    except Exception as e:print(f"FATAL {type(e).__name__}: {e}",file=sys.stderr);raise
