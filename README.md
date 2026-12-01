# Sol_test — SOLUSDT V2.0 research engine

Automated OKX public-market-data analysis and seven-indicator framework. **No order execution or private account data.** Charts are embedded in the latest report; forward signal outcomes and win rate are tracked in the persistent signal ledger.

## Automated schedule
- Actions checks every 5 minutes; scheduled analysis is eligible within a 10-minute catch-up window after each Beijing quarter-hour (:00, :15, :30, :45).
- A persisted slot marker prevents duplicate reports for the same quarter-hour. If report generation fails, a later polling run retries during the same window.
- GitHub schedule can still be delayed or skipped; this improves recovery but is not an absolute SLA.
- Manual workflow dispatch and push-based testing remain available.

## Latest report (auto-updated)
Every run replaces the report below, including inline charts and accumulated signal statistics.

<!-- LIVE_REPORT_START -->

# SOLUSDT 七指标协同 V2.0 — OKX 自动报告
北京时间：2026-12-01 10:59:19
数据源：OKX 永续（SOLUSDT）
状态：成功

> 仅研究，不自动交易；仅采用已收盘K线。

## 多周期概览
|周期|收盘价|偏向|多分/8|RSI|ADX|MACD柱|
|---|---:|---|---:|---:|---:|---:|
|4h|72.5100|震荡/分歧|5|57.94|16.23|0.01617|
|2h|72.0900|偏多|8|56.20|19.84|0.09329|
|1h|72.0900|偏多|8|57.61|18.04|0.15536|
|30m|73.6500|偏多|8|72.72|27.18|0.21143|
|15m|73.4600|偏多|8|70.46|46.43|0.09963|

## 衍生数据接口
|数据项|状态|
|---|---|
|funding|成功|
|open_interest|成功|
|taker_volume|成功|
|global_long_short|成功|
|top_trader_position_ratio|成功|
|oi_history|成功|

## 图表
![多周期技术分析](docs/report-assets/multi_tf_latest.png)

![衍生数据仪表盘](docs/report-assets/derivatives_latest.png)

## 交易指令
**做多**
- 入场参考：73.4600
- 止损：72.9184
- TP1：74.2724（1.5R）
- TP2：74.8140（2.5R）
- 有效期：4小时
- 规则：4个核心周期至少3个同向，15M确认且衍生数据至少2/3同向

## 信号记录与累计统计
- TP1先触及为胜，止损先触及为负；同一15M K线同时触及按止损计；4小时到期不计胜率。
- 累计信号：2
- 已结算：0（胜0 / 负0）
- 胜率：暂无已结算样本
- 过期：0；未结算：2
- 累计净R：0.00R
- 持续记录：[data/trade_signals.csv](data/trade_signals.csv)

|北京时间|方向|入场|SL|TP1|结果|R|
|---|---|---:|---:|---:|---|---:|
|2026-12-01 10:35:02|long|73.6500|73.1055|74.4667|OPEN||
|2026-12-01 10:59:19|long|73.4600|72.9184|74.2724|OPEN||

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
