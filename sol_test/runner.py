import os
import time
from datetime import datetime,timezone,timedelta
from .config import TFS,HORIZONS,REPORT,ROOT
from .okx import OKX,DataUnavailable
from .analysis import analyze
from .strategy import predict,HORIZON_MODELS
from .simulation import open_trade,validate
from .persistence import load,save
from .quality import validate_market_data
def chart(path,title,labels,values,suffix=""):
 w,h=760,250;left,right,top,bottom=65,20,42,45;lo=min(values+[0]);hi=max(values+[0]);span=(hi-lo) or 1
 bars=[];slot=(w-left-right)/max(1,len(values))
 for i,(lab,val) in enumerate(zip(labels,values)):
  bh=(h-top-bottom)*abs(val)/span;x=left+i*slot+slot*.18;y=top+(h-top-bottom)*(hi-max(val,0))/span if val>=0 else top+(h-top-bottom)*hi/span
  bars.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{slot*.64:.1f}" height="{max(1,bh):.1f}" fill="{"#16a34a" if val>=0 else "#dc2626"}"/><text x="{x+slot*.32:.1f}" y="{h-18}" text-anchor="middle" font-size="12">{lab}</text><text x="{x+slot*.32:.1f}" y="{max(15,y-5):.1f}" text-anchor="middle" font-size="11">{val:.2f}{suffix}</text>')
 svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect width="100%" height="100%" fill="#fff"/><text x="{left}" y="25" font-size="17" font-weight="bold">{title}</text><line x1="{left}" y1="{h-bottom}" x2="{w-right}" y2="{h-bottom}" stroke="#777"/>{"".join(bars)}</svg>'
 (ROOT/path).parent.mkdir(parents=True,exist_ok=True);(ROOT/path).write_text(svg,encoding="utf-8")
def main():
 state=load();state.setdefault("market_snapshot",{});state.setdefault("events",[]);now=int(time.time()*1000);api=OKX(state.get("request_guard",{}));cs={}
 try:
  for tf in TFS:cs[tf]=api.candles(tf,100)
  d=api.derivatives();d["previous_oi"]=state["market_snapshot"].get("oi")
  quality=validate_market_data(cs,d,now)
  dims=analyze(cs["15m"],d)
  dims["atr_by_horizon"]={"2h":analyze(cs["2H"],d)["volatility_risk"]["atr14"],"4h":analyze(cs["4H"],d)["volatility_risk"]["atr14"]}
  dims["meta"]["close"]=float(d["ticker"][0]["last"])
  dims["multi_timeframe"]={tf:{"close":analyze(cs[tf],d)["meta"]["close"],"trend":analyze(cs[tf],d)["trend"],"momentum":analyze(cs[tf],d)["momentum"]} for tf in ("15m","30m","1H","2H","4H")}
  before={k:v.get("status") for k,v in state["trades"].items()}
  validate(state,{"2h":cs["5m"],"4h":cs["5m"]},now)
  for k,v in state["trades"].items():
   if before.get(k)=="OPEN" and v.get("status")=="CLOSED":state["events"].append({"event":"TRADE_CLOSED","trade_id":k,"outcome":v.get("outcome"),"timestamp_ms":now})
  preds=[]
  for h in HORIZONS:
   p=predict(dims,h,state,now);preds.append(p);state["predictions"].append(p);state["events"].append({"event":"PREDICTION_CREATED","prediction_id":p["prediction_id"],"horizon":h,"direction":p["direction"],"timestamp_ms":now})
   t=open_trade(p)
   if t and not any(x["horizon"]==h and x["direction"]==p["direction"] and x["status"]=="OPEN" for x in state["trades"].values()):
    state["trades"][t["trade_id"]]=t;state["events"].append({"event":"PAPER_TRADE_OPENED","trade_id":t["trade_id"],"timestamp_ms":now})
  state["predictions"]=state["predictions"][-500:];state["events"]=state["events"][-2000:]
  state["strategy_registry"]={h:{"version":HORIZON_MODELS[h]["version"],"status":"active"} for h in HORIZONS}
  current_oi=float(d["open_interest"][0].get("oi",0));state["market_snapshot"]={"oi":current_oi,"updated_at_ms":now}
  state["data_quality"]=quality;state["last_successful_run_ms"]=now;state["request_guard"]={"last_calls":dict(api.last),"cooldown_until":api.cooldown};schedule_slot=os.environ.get("SCHEDULE_SLOT");state["last_schedule_slot"]=schedule_slot if schedule_slot else state.get("last_schedule_slot")
  labels=["5m","15m","30m","1H","2H","4H"];returns=[]
  for tf in labels:
   z=[c for c in cs[tf] if c.confirm];returns.append((z[-1].close/z[-2].close-1)*100 if len(z)>1 else 0)
  chart("report/multitimeframe_returns.svg","SOL price change by timeframe",labels,returns,"%")
  previous=d.get("previous_oi");oi_change=(current_oi/float(previous)-1)*100 if previous else 0
  chart("report/derivatives_oi.svg","Open interest change since previous run",["OI Δ"],[oi_change],"%")
  tak=d["taker"][0];sell=float(tak[1]);buy=float(tak[2]);chart("report/taker_flow.svg","Taker buy / sell volume",["Buy","Sell"],[buy,-sell])
  render(state,preds,dims,quality,now);save(state)
 except Exception as e:
  quality={"ok":False,"message":str(e)};state["data_quality"]=quality;state["request_guard"]={"last_calls":dict(api.last),"cooldown_until":api.cooldown}
  preds=[{"horizon":h,"direction":"BLOCK","entry_price":0,"take_profit":None,"stop_loss":None,"probability_tp":None,"samples":0,"reason":"数据异常，阻断新交易"} for h in HORIZONS]
  render(state,preds,{},quality,now);save(state);print("BLOCK:",e)
def _number(value, digits=2):
 if value is None:return "不可用"
 try:return format(float(value), ",.%df" % digits)
 except (TypeError,ValueError):return "不可用"
def _bias(score):
 if score is None:return "数据不足"
 try:score=float(score)
 except (TypeError,ValueError):return "数据不足"
 return "偏多" if score>0 else "偏空" if score<0 else "中性"
def _six_dimension_rows(d):
 specs=[
  ("trend","趋势结构",lambda v:"收盘 %s；MA20 %s；MA60 %s；EMA9 %s；EMA21 %s" % (_number(v.get("close")),_number(v.get("ma20")),_number(v.get("ma60")),_number(v.get("ema9")),_number(v.get("ema21"))),lambda v:"价格与均线排列显示多头结构" if v.get("score")==1 else "价格与均线排列显示空头结构" if v.get("score")==-1 else "均线方向未形成明确共振"),
  ("momentum","动能状态",lambda v:"RSI %s；MACD柱 %s" % (_number(v.get("rsi14"),1),_number(v.get("macd_hist"),4)),lambda v:"RSI与MACD动能同步偏强" if v.get("score")==1 else "RSI与MACD动能同步偏弱" if v.get("score")==-1 else "RSI与MACD尚未形成一致方向"),
  ("derivatives_position","持仓变化",lambda v:"OI变化 %s 张；前值基准 %s" % (_number(v.get("oi_delta")),"可用" if v.get("oi_previous_available") else "不可用"),lambda v:"持仓量较上次采样增加" if v.get("score")==1 else "持仓量较上次采样减少" if v.get("score")==-1 else "持仓量变化中性或缺少有效基准"),
  ("aggressive_flow","主动买卖力量",lambda v:"主动买入 %s；主动卖出 %s；订单簿偏向 %s" % (_number(v.get("buy_volume")),_number(v.get("sell_volume")),_bias(v.get("order_book_score"))),lambda v:"主动买入量高于主动卖出量" if v.get("score")==1 else "主动卖出量高于主动买入量" if v.get("score")==-1 else "主动买卖量持平或数据不足"),
  ("sentiment_positioning","市场情绪与仓位",lambda v:"多空账户比 %s；资金费率 %s" % (_number(v.get("long_short_ratio"),3),_number(v.get("funding_rate"),6)),lambda v:"综合仓位与资金费率倾向偏多" if (v.get("score") or 0)>0 else "综合仓位与资金费率倾向偏空" if (v.get("score") or 0)<0 else "情绪与仓位信号中性或数据不足"),
  ("volatility_risk","波动与风险",lambda v:"ATR14 %s；布林带宽度 %s" % (_number(v.get("atr14")),_number(v.get("bollinger_width"),4)),lambda v:"波动指标可用，需结合ATR设置风险边界" if v.get("atr14") is not None else "波动数据不足，暂不能可靠评估风险")
 ]
 lines=["| 分析维度 | 状态 | 关键数据 | 分析结论 |","|---|---|---|---|"]
 for key,label,data_fn,conclusion_fn in specs:
  value=d.get(key) if isinstance(d,dict) else None
  if not isinstance(value,dict):value={}
  state=_bias(value.get("score")) if key!="volatility_risk" else ("可评估" if value.get("atr14") is not None else "数据不足")
  lines.append("| %s | %s | %s | %s |" % (label,state,data_fn(value),conclusion_fn(value)))
 return lines
def render(s,ps,d,q,now):
 dt=datetime.fromtimestamp(now/1000,timezone.utc)+timedelta(hours=8)
 L=["# SOL 永续合约多维度预测与模拟交易报告","",f"> 更新时间（北京时间）：{dt:%Y-%m-%d %H:%M:%S} · OKX SOL-USDT-SWAP · 模拟模式","","## 1. 最新预测与交易指令","","| 周期 | 方向 | 入场参考价 | 止盈 | 止损 | TP概率 | 样本 | 说明 |","|---|---|---:|---:|---:|---:|---:|---|"]
 for p in ps:
  prob=f'{p["probability_tp"]:.1%}' if p["probability_tp"] is not None else "样本不足"
  L.append(f'| {p["horizon"]} | **{p["direction"]}** | {p["entry_price"]:.2f} | {p["take_profit"]:.2f} | {p["stop_loss"]:.2f} | {prob} | {p["samples"]} | {p["reason"]} |' if p["take_profit"] else f'| {p["horizon"]} | **{p["direction"]}** | — | — | — | 样本不足 | {p["samples"]} | {p["reason"]} |')
 L += ["","## 2. 多周期行情与衍生品图表","","![多周期价格变化](report/multitimeframe_returns.svg)","","![持仓量变化](report/derivatives_oi.svg)","","![主动买卖量](report/taker_flow.svg)","","## 3. 六维市场分析",""]
 L += _six_dimension_rows(d)
 L += ["","","## 4. 模拟交易绩效","","| 周期 | 方向 | 样本 | TP | SL | 过期 | 歧义 | TP概率 | 胜率 |","|---|---|---:|---:|---:|---:|---:|---:|---:|"]
 for h in HORIZONS:
  for direction in ("LONG","SHORT"):
   ts=[t for t in s["trades"].values() if t["horizon"]==h and t["direction"]==direction and t["status"]=="CLOSED"]
   wins=sum(t.get("outcome")=="WIN" for t in ts);losses=sum(t.get("outcome")=="LOSS" for t in ts);expired=sum(t.get("outcome")=="EXPIRED" for t in ts);amb=sum(t.get("outcome")=="AMBIGUOUS" for t in ts)
   tp_prob=f"{wins/len(ts):.1%}" if ts else "样本不足";win_rate=f"{wins/(wins+losses):.1%}" if wins+losses else "样本不足"
   L.append(f"| {h} | {direction} | {len(ts)} | {wins} | {losses} | {expired} | {amb} | {tp_prob} | {win_rate} |")
 L += ["","","## 5. 模拟交易账本","","| 周期 | 方向 | 入场 | TP | SL | 状态/结果 | 策略版本 |","|---|---|---:|---:|---:|---|---|"]
 for t in list(s["trades"].values())[-30:]:L.append(f'| {t["horizon"]} | {t["direction"]} | {t["entry_price"]:.2f} | {t["take_profit"]:.2f} | {t["stop_loss"]:.2f} | {t.get("outcome") or t["status"]} | {t["strategy_version"]} |')
 if not s["trades"]:L.append("| — | — | — | — | — | 暂无模拟交易 | — |")
 L += ["","","## 6. 策略版本与优化审计","","- 2h/4h策略版本独立登记，当前均为 1.0.0。","- 自动优化模式：AUTO；验收门槛已建立，但自动候选生成与样本外回测流程尚未上线，当前不会自动修改策略。","- 本次策略变更：无策略变更。","- ATR TP/SL 初始系数尚未完成样本外验证，不代表最优参数。","","## 7. 数据质量与系统状态","",f'- 状态：{"正常" if q["ok"] else "BLOCK：禁止新交易指令"}',f'- 说明：{q["message"]}',"","### K线质量检查","","| 周期 | 已确认K线 | 最新K线时间（UTC） | 时间缺口 |","|---|---:|---|---:|"]
 for tf,item in q.get("candles",{}).items():
  stamp=datetime.fromtimestamp(item["latest_ts"]/1000,timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
  L.append(f'| {tf} | {item["confirmed"]} | {stamp} | {item["gap_count"]} |')
 if not q.get("candles"):L.append("| — | — | 未完成 | — |")
 L += ["","### 衍生品数据时间检查","","| 数据项 | 接口时间字段（UTC） |","|---|---|"]
 for name,item in q.get("derivatives",{}).items():
  stamp=datetime.fromtimestamp(item["ts"]/1000,timezone.utc).strftime("%Y-%m-%d %H:%M:%S") if item.get("ts") else "接口未提供时间戳"
  L.append(f"| {name} | {stamp} |")
 if not q.get("derivatives"):L.append("| — | 未完成 |")
 L += ["","- 仅使用OKX公共数据；无API Key；无真实下单功能。","- 计划运行：北京时间每小时 :01、:16、:31、:46；若GitHub调度延迟，备用触发会在15分钟窗口内补跑，每个时段最多执行一次。","- 2h/4h独立校准；5m验证；同根K线同时触及TP/SL标记歧义。","- 历史预测、事件和模拟交易保存在 state/system_state.json。","- 当前每次只拉取最近100根K线；尚未建立完整多年历史K线库，不得将当前数据直接当作一年期历史回测数据。","- 本次策略优化：无策略变更。"]
 tmp=REPORT.with_suffix(".tmp");tmp.write_text("\n".join(L)+"\n",encoding="utf-8");tmp.replace(REPORT)
