# Sol_test — SOLUSDT V2.0 research engine

Initial GitHub Actions implementation for Binance public-market-data checks and the SOLUSDT seven-indicator framework. **No order execution or private account data.**

## Development workflow
- This is a personal research project; development and fixes are committed directly to `main`.
- GitHub Actions is used for testing and market-data validation after changes.
- Stable milestones may be tagged (for example, `v0.1.0`) for rollback/reference. No long-lived development branches or PR workflow.

## Run workflow
1. Open Actions.
2. Select “SOLUSDT V2 analysis (manual)”.
3. Click Run workflow and use SOLUSDT (or another futures symbol).
4. Download the run artifact for Markdown report, JSON, and chart.

## Current scope
- Public Binance USDⓈ-M Futures endpoints; no API key.
- Completed candle data: 4h, 2h, 1h, 30m, 15m.
- Ichimoku (9/26/52), MA (20/60/120), EMA (9/21/55), Supertrend (ATR10, multiplier 3), RSI14, DMI/ADX14, MACD (12/26/9).
- Funding, OI, taker ratio, global long/short, top-trader position ratio and OI history endpoints attempted; failed requests are marked.
- Output files: report.md, analysis.json, multi_tf_chart.png.

## Roadmap
1. Confirm Actions runner access to Binance and data quality.
2. Verify indicator outputs against reference libraries/calculations.
3. Implement observation zones and the 15-minute candle-close entry confirmation.
4. Implement SL/TP and chronological backtesting with conservative handling of TP/SL conflicts.
5. Improve chart/report layout and strategy metrics.

Local: install requirements, run pytest, then python src/main.py.
