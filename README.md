# Sol_test — SOLUSDT V2.0 research engine

Automated research project for OKX public-market-data checks and the SOLUSDT seven-indicator framework. **No order execution or private account data.**

## Automated schedule
- Scheduled every 15 minutes, at Beijing time minute offsets :01, :16, :31, and :46, all day.
- GitHub Actions schedule uses UTC; the minute offsets remain the same after the UTC+8 conversion.
- Manual workflow dispatch remains available for one-off tests.

## Latest report (auto-updated)
The report below is replaced by every run, including diagnostic reports when market data fetches fail. Open this README in the GitHub app/client to view the latest summary without downloading artifacts.

<!-- LIVE_REPORT_START -->

# SOLUSDT 七指标协同 V2.0 — OKX 自动运行报告
北京时间：2026-12-01 09:46:09
数据源：OKX 永续合约（SOLUSDT）
运行状态：成功

 > 仅研究与工程测试；不自动交易。只采用已收盘K线。

## 多周期概览
|周期|收盘价|偏向|多分/8|RSI14|ADX|MACD柱|
|---|---:|---|---:|---:|---:|---:|
|4h|72.5100|震荡/分歧|5|57.93766531860736|16.23058590846169|0.016174221582702375|
|2h|72.5100|偏多|8|59.74874133235038|20.948550348236257|0.0567802470749234|
|1h|72.2000|偏多|8|58.88098640348806|17.239357306940892|0.1527734041927427|
|30m|71.9700|偏多|8|58.29183862009079|24.188688768391927|0.15975057625067607|
|15m|72.1700|偏多|7|58.86757165808355|42.439060333983264|-0.021939166968018675|

## 衍生品接口检查
- funding: 已取得响应
- open_interest: 已取得响应
- taker_volume: 请求失败
  - 错误详情: /api/v5/rubik/stat/taker-volume failed across OKX host attempts: https://www.okx.com: HTTP 400 {"code":"50014","data":[],"error_message":"","msg":"instType can’t be empty"} || https://okx.com: HTTP 400 {"code":"50014","data":[],"error_message":"","msg":"instType can’t be empty"}
- global_long_short: 已取得响应
- top_trader_position_ratio: 请求失败
  - 错误详情: /api/v5/rubik/stat/contracts/long-short-position-ratio failed across OKX host attempts: https://www.okx.com: HTTP 404 {"code":404,"data":{},"detailMsg":"","error_code":"404","error_message":"Not Found","msg":"Not Found"} || https://okx.com: HTTP 404 {"code":404,"data":{},"detailMsg":"","error_code":"404","error_message":"Not Found","msg":"Not Found"}
- oi_history: 已取得响应

## 运行诊断

## 图表
多周期趋势图见附件 multi_tf_chart.png。

## 当前版本边界
- 当前版本完成 OKX 数据获取、指标摘要、多周期图表。
- OKX K线不包含 Binance 的 taker-buy 字段；taker-volume 使用独立衍生接口尝试获取。
- 入场观察区、15分钟收盘确认、止盈止损和信号回测尚未实现。
- Supertrend及DMI/ADX计算需与独立实现进一步核验。

<!-- LIVE_REPORT_END -->

## Development workflow
- This is a personal research project; development and fixes are committed directly to `main`.
- GitHub Actions is used for testing and market-data validation after changes.
- Stable milestones may be tagged (for example, `v0.1.0`) for rollback/reference. No long-lived development branches or PR workflow.

## Run workflow manually
1. Open Actions.
2. Select “SOLUSDT V2 analysis (scheduled + manual)”.
3. Click Run workflow and use SOLUSDT (or another futures symbol).
4. Download the run artifact for JSON and chart; latest Markdown summary is also visible in this README.

## Current scope
- Public OKX REST market-data endpoints; no API key.
- Completed candle data: 4h, 2h, 1h, 30m, 15m.
- Ichimoku (9/26/52), MA (20/60/120), EMA (9/21/55), Supertrend (ATR10, multiplier 3), RSI14, DMI/ADX14, MACD (12/26/9).
- Funding, OI, taker-volume, long/short account and top-trader ratios, and OI history endpoints attempted; failed requests are marked. OKX candles do not include Binance-style taker-buy columns.
- Output files: report.md, analysis.json, multi_tf_chart.png (uploaded as workflow artifacts).

## Roadmap
1. Confirm Actions runner access to OKX and data quality.
2. Verify indicator outputs against reference libraries/calculations.
3. Implement observation zones and the 15-minute candle-close entry confirmation.
4. Implement SL/TP and chronological backtesting with conservative handling of TP/SL conflicts.
5. Improve chart/report layout and strategy metrics.

Local: install requirements, run pytest, then python src/main.py.
