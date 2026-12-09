# Sol_test

SOL-USDT-SWAP multi-source research framework. OKX MCP is the sole source of truth for strategy candles, prices and signal outcomes.

## Execution

- Workflow: .github/workflows/exchange-mcp-healthcheck.yml
- Main script: scripts/run_sol_research.py
- Trigger: manual only (workflow_dispatch); no schedule and no push trigger.
- Branch: main only.
- Each successful run replaces the report section in this README and commits the refreshed report and signal state to main.
- No orders are placed.

## Component responsibilities

| Component | Responsibility |
|---|---|
| OKX MCP | Sole source for SOL perpetual ticker, 5m/15m/30m/1h candles, funding, OI and order book |
| TraderSpy MCP | Supplementary indicators, AI signal feed/statistics and OKX smart-money context |
| Sperax Trading Desk MCP | Independent SOL 4h market/risk review |
| Local Python engine | RSI signal generation, signal lifecycle, 5m TP/SL validation and win-rate statistics |
| GitHub Actions | Manual orchestration, state persistence and README update |

TraderSpy signal/indicator feeds may use other exchanges and are research context only. They do not replace OKX-based strategy signals. Sperax daily-candle backtests are not used as intraday signal validation.

## Strategy

- RSI(14), independently calculated on 15m and 30m OKX candles.
- Long: RSI crosses upward through 50 or 70.
- Short: RSI crosses downward through 50 or 30.
- Entry reference: trigger candle midpoint (high + low) / 2.
- Take profit: 1.2%; stop loss: 2.5%, measured from the trigger candle midpoint.
- 5m OKX candles validate outcomes. Same-candle TP/SL collision is conservatively counted as a stop.
- Active signals expire after four hours; expired signals are excluded from win-rate denominator.
- data/signal_state.json persists between Actions runs.

## One-time setup

1. Open repository Settings → Secrets and variables → Actions.
2. Add a repository secret named TRADERSPY_API_KEY.
3. Generate a personal TraderSpy MCP key and save it as that secret. Never commit the key.
4. Open Actions → SOL perpetual research (manual) → Run workflow.

OKX market-only MCP does not require an API key. Sperax MCP does not require authentication. If the TraderSpy secret is absent, the workflow still attempts OKX and Sperax and records TraderSpy as unavailable.

## Safety

- OKX MCP starts with --modules market; no account, trading, transfer or withdrawal modules are loaded.
- TraderSpy and Sperax are read-only research services.
- No live or simulated orders are submitted.
- Raw outputs are uploaded as a 14-day Actions artifact; the human-readable report is embedded below.

---

<!-- SOL-REPORT:START -->
_Run the workflow manually from GitHub Actions to generate the first report._
<!-- SOL-REPORT:END -->
