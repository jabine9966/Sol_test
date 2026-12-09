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
## SOL 永续研究报告

- UTC运行时间：2026-12-09T16:12:27+00:00
- 合约：SOL-USDT-SWAP；唯一策略数据源：OKX MCP；仅研究/模拟，不下单
- 最新15m收盘价：**62.78**
- K线数量：5m 299 / 15m 199 / 30m 199 / 1h 119

### OKX 行情及衍生品

| 项目 | 数据摘要 |
|---|---|
| Ticker | {"tool": "market_get_ticker", "ok": true, "data": {"endpoint": "GET /api/v5/market/ticker", "requestTime": "2026-12-09T16:12:35.892Z", "data": [{"instType": "SWAP", "instId": "SOL-USDT-SWAP", "last": "62.44", "lastSz": "0.5", "askPx": "62.45", "askSz": "656.49", "bidPx": "62.44", "bidSz": "1847.65", |
| Funding | {"tool": "market_get_funding_rate", "ok": true, "data": {"endpoint": "GET /api/v5/public/funding-rate", "requestTime": "2026-12-09T16:12:38.534Z", "data": [{"formulaType": "withRate", "fundingRate": "-0.0000928616037738", "fundingTime": "1796860800000", "impactValue": "20000.0000000000000000", "inst |
| OI | {"tool": "market_get_open_interest", "error": true, "type": "ValidationError", "message": "Missing required parameter \"instType\".", "timestamp": "2026-12-09T16:12:38.887Z", "serverVersion": "1.5.2", "capabilities": {"readOnly": false, "hasAuth": false, "demo": false, "moduleAvailability": {"market |
| Order book | {"tool": "market_get_orderbook", "ok": true, "data": {"endpoint": "GET /api/v5/market/books", "requestTime": "2026-12-09T16:12:39.433Z", "data": [{"asks": [["62.49", "1303.38", "0", "25"], ["62.5", "993.69", "0", "87"], ["62.51", "685.96", "0", "62"], ["62.52", "999.34", "0", "68"], ["62.53", "628.6 |

### TraderSpy 研究与信号参考

- 连接：未连接/未授权；工具数：0
- 技术指标："TRADERSPY_API_KEY secret missing"
- AI信号："无结果"
- 信号统计："无结果"
- OKX聪明钱仓位："无结果"

### Sperax 独立复核

- 连接：成功；SOL 4h分析："无结果"

### OKX策略信号

RSI(14)趋势穿越：15m/30m独立计算；多头上穿50/70，空头下穿50/30。入场参考为触发K线中点，止盈1.2%，止损2.5%。5m K线验证；同一根5m K线同时触及TP/SL时保守按止损处理。

| 周期 | 方向 | 条件 | 入场 | 止盈 | 止损 | 状态 |
|---|---|---|---:|---:|---:|---|
| — | — | 暂无 | — | — | — | — |

### 信号效果统计

- 累计 0；待追踪 0；胜 0；负 0；过期 0
- 已结算胜率：暂无已结算样本
- 本轮新增 0；本轮结算 0

### 数据质量与限制

- OKX工具异常：{}
- TraderSpy信号/指标可能使用其他交易所行情，只作为辅助研究，不覆盖OKX策略信号。
- Sperax用于独立市场/风险复核，不将其日线回测当作15m/30m胜率。
- 本程序不提交订单；历史统计不代表未来收益。
<!-- SOL-REPORT:END -->
