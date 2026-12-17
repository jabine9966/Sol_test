# 数据接入契约（当前生产路径）

## 市场数据：QwenPaw → GitHub 快照

GitHub Actions不再直接请求Binance，也不再依赖Cloudflare Binance代理。生产市场数据源为仓库内QwenPaw维护的 `data/binance/latest/` 快照目录。

必须存在：`manifest.json`、`klines.json`、`open_interest.json`、`taker_flow.json`、`top_trader_accounts.json`、`top_trader_positions.json`、`global_account_ratio.json`、`orderbook.json`、`mark_premium_funding.json`。

manifest必须为 `status=completed`、`symbol=SOLUSDT`，八个数据集全部为 `ok`。快照文件的 `schema_version` 必须为1，时间戳为Unix毫秒或带时区ISO-8601。未收盘K线会按manifest采集时间过滤，不得用于指标和策略。

K线周期为5m/15m/30m/1h/2h/4h。衍生品序列以5m原始粒度为基础，程序计算5m/15m/30m/1h/2h/4h/8h窗口：
- OI：`open_interest.json.data.history_5m` 的 `sumOpenInterest` 和 `sumOpenInterestValue`
- 主动买卖/CVD：`taker_flow.json.data` 的 `buyVol`、`sellVol`
- Top Trader账户比例：`top_trader_accounts.json.data`
- Top Trader持仓比例：`top_trader_positions.json.data`
- 全市场账户多空比：`global_account_ratio.json.data`，对应Binance `globalLongShortAccountRatio`
- 订单簿：`orderbook.json.data.bids/asks`
- 资金费率：`mark_premium_funding.json.data.premium_index`

全市场账户多空比与Top Trader账户/持仓比例是不同统计总体，必须分别展示；这些聚合指标都不是单个巨鲸账户或实际逐笔成交。单账户巨鲸监测继续使用独立TraderSpy接入，不得混用。

## Supabase持久化

GitHub Actions使用 `SUPABASE_URL` 与 `SUPABASE_SERVICE_ROLE_KEY`。Service Role Key只能保存在Actions secrets，不得写入仓库、README、前端或日志。

每次完整运行：校验QwenPaw manifest和八个数据集；过滤未收盘K线；将K线、OI、主动买卖/CVD、全市场账户多空比、Top Trader比例和资金费率按现有唯一约束upsert到Supabase；执行可用的TraderSpy巨鲸扫描；生成技术分析和交易信号；将报告结构化写入 `market_reports`；更新仓库README和SVG图表。

QwenPaw快照每15分钟上传一次，GitHub只保留最新快照；历史K线和聚合衍生品观察由GitHub Actions持续写入Supabase。采集缺失、快照过期或校验失败时必须明确标注，过期快照禁止产生新开仓信号。

## 历史胜率与概率

历史概率统计由GitHub现有 `data/signals.csv`、`scripts/track_signals.py`、`data/statistics.json` 和 `.github/workflows/track-signals.yml` 独立负责。报告只读取 `data/statistics.json`；不得修改CSV字段、OKX 1m价格触及验证状态机、统计公式或该工作流。该统计是价格触及代理验证，不代表Binance真实成交或账户盈亏。