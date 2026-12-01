# Sol_test — SOLUSDT V2.0 research engine

Automated OKX public-market-data analysis and seven-indicator framework. **No order execution or private account data.** Charts are embedded in the latest report; forward signal outcomes and win rate are tracked in the persistent signal ledger.

## Automated schedule
- Scheduled every 15 minutes, Beijing time :01, :16, :31, :46.
- GitHub Actions uses UTC; the minute offsets remain the same.
- Manual workflow dispatch available.

## Latest report (auto-updated)
Every run replaces the report below, including inline charts and accumulated signal statistics.

<!-- LIVE_REPORT_START -->
<!-- LIVE_REPORT_END -->

## Development workflow
- Main-only; commits directly to main.
- Pushes and scheduled runs execute tests and OKX data checks.
- Signal ledger: data/trade_signals.csv. Win rate excludes open/expired signals.

## Scope
- Public OKX API; no key.
- Closed candles: 4h, 2h, 1h, 30m, 15m.
- Ichimoku, MA, EMA, Supertrend, RSI, DMI/ADX, MACD.
- Funding, OI, taker volume, global/top-trader L/S ratios, OI history.
- Signal filter: 3/4 core TF alignment + 15M close confirmation + 2/3 derivatives votes.
- Entry at confirmed close, SL=1.2xATR10, TP1=1.5R, TP2=2.5R, 4h expiry.
- Forward tracking only; no historical backtest yet.
