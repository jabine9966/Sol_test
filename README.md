# Sol_test — SOLUSDT V2.0 research engine

Automated OKX public-market-data analysis and seven-indicator framework. **No order execution or private account data.** Charts are embedded in the latest report; forward signal outcomes and win rate are tracked in the persistent signal ledger.

## Automated schedule
- Actions checks every 5 minutes; target report times are Beijing 00:01, 00:16, 00:31, 00:46 (quarter-hour marks shifted +1 minute), with a 10-minute catch-up window after each target.
- A persisted slot marker prevents duplicate reports for the same quarter-hour. If report generation fails, a later polling run retries during the same window.
- GitHub schedule can still be delayed or skipped; this improves recovery but is not an absolute SLA.
- Manual workflow dispatch and push-based testing remain available.

## Latest report (auto-updated)
Every run replaces the report below, including inline charts and accumulated signal statistics.

<!-- LIVE_REPORT_START -->

# SOLUSDT 七指标协同 V2.0 — OKX 自动报告
北京时间：2026-12-01 12:12:23
数据源：OKX 永续（SOLUSDT）
状态：成功

> 仅研究，不自动交易；仅采用已收盘K线。

## 多周期概览
|周期|收盘价|偏向|多分/8|RSI|ADX|MACD柱|MA20|MA60|BB上轨|BB中轨|BB下轨|
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|4h|73.8900|偏多|7|64.04|15.35|0.17184|71.3095|70.8973|73.0926|71.3095|69.5264|
|2h|73.8900|偏多|8|65.63|20.23|0.22587|71.5655|71.4193|73.1593|71.5655|69.9717|
|1h|73.8900|偏多|8|69.41|22.58|0.30661|71.4925|71.1695|73.4215|71.4925|69.5635|
|30m|73.8900|偏多|8|73.86|33.56|0.25983|71.8425|71.4748|74.2093|71.8425|69.4757|
|15m|73.8900|偏多|8|74.07|52.94|0.10570|72.7980|71.5028|74.2064|72.7980|71.3896|

## 图表
![多周期技术分析](docs/report-assets/multi_tf_latest.png)

![衍生数据仪表盘](docs/report-assets/derivatives_latest.png)

## 交易指令
**做多**
- 入场参考：73.8900
- 止损：73.3906
- TP1：74.6391（1.5R）
- TP2：75.1386（2.5R）
- 有效期：4小时
- 规则：4个核心周期至少3个同向，15M确认且衍生数据至少2/3同向

## 信号记录与累计统计
- TP1先触及为胜，止损先触及为负；同一15M K线同时触及按止损计；4小时到期不计胜率。
- 累计信号：3
- 已结算：0（胜0 / 负0）
- 胜率：暂无已结算样本
- 过期：0；未结算：3
- 累计净R：0.00R
- 持续记录：[data/trade_signals.csv](data/trade_signals.csv)

|北京时间|方向|入场|SL|TP1|结果|R|
|---|---|---:|---:|---:|---|---:|
|2026-12-01 10:35:02|long|73.6500|73.1055|74.4667|OPEN||
|2026-12-01 10:59:19|long|73.4600|72.9184|74.2724|OPEN||
|2026-12-01 12:12:23|long|73.8900|73.3906|74.6391|OPEN||

## 规则摘要
- 信号：4H/2H/1H/30M至少3周期同向；15M收盘确认；衍生数据3项至少2项同向。
- 入场为确认收盘价；SL=1.2×ATR10，TP1=1.5R、TP2=2.5R，4小时追踪。
- 胜率只统计已结算WIN/LOSS；OPEN与EXPIRED排除。此为前向观察，尚非完整历史回测。

<!-- LIVE_REPORT_END -->

## Development workflow
- Main-only; commits directly to main.
- Pushes and scheduled runs execute tests and OKX data checks.
- Signal ledger: data/trade_signals.csv. Win rate excludes open/expired signals.

## Scope
- Public OKX API; no key.
- Closed candles: 4h, 2h, 1h, 30m, 15m.
- Ichimoku, MA20/60/120, EMA, Supertrend, RSI, DMI/ADX, MACD, Bollinger Bands (20, 2).
- Funding, OI, taker volume, global/top-trader L/S ratios, OI history.
- Signal filter: 3/4 core TF alignment + 15M close confirmation + 2/3 derivatives votes.
- Entry at confirmed close, SL=1.2xATR10, TP1=1.5R, TP2=2.5R, 4h expiry.
- Forward tracking only; no historical backtest yet.
