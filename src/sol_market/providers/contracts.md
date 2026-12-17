# 数据接入契约（当前生产路径）

## 市场数据：QwenPaw → GitHub 快照

GitHub Actions不再直接请求Binance，也不再依赖Cloudflare Binance代理。生产市场数据源为仓库内QwenPaw维护的 `data/binance/latest/` 快照目录。

必须存在：`manifest.json`、`klines.json`、`open_interest.json`、`taker_flow.json`、`top_trader_accounts.json`、`top_trader_positions.json`、`orderbook.json`、`mark_premium_funding.json`。

manifest必须为 `status=completed`、`symbol=SOLUSDT`，七个数据集全部为 `ok`。快照文件的 `schema_version` 必须为1，时间戳为Unix毫秒或带时区ISO-8601。未收盘K线会按manifest采集时间过滤，不得用于指标和策略。

K线周期为5m/15m/30m/1h/2h/4h。衍生品序列以5m原始粒度为基础，程序计算5m/15m/30m/1h/2h/4h/8h窗口：
- OI：`open_interest.json.data.history_5m` 的 `sumOpenInterest` 和 `sumOpenInterestValue`
- 主动买卖/CVD：`taker_flow.json.data` 的 `buyVol`、`sellVol`
- Top Trader账户比例：`top_trader_accounts.json.data`
- Top Trader持仓比例：`top_trader_positions.json.data`
- 订单簿：`orderbook.json.data.bids/asks`
- 资金费率：`mark_premium_funding.json.data.premium_index`

Top Trader账户/持仓比例是交易所聚合指标，不是单个巨鲸账户或实际逐笔成交。单账户巨鲸监测继续使用独立TraderSpy接入，不得混用。

## Supabase持久化

GitHub Actions使用 `SUPABASE_URL` 与 `SUPABASE_SERVICE_ROLE_KEY`。Service Role Key只能保存在Actions secrets，不得写入仓库、README、前端或日志。

每次完整运行：校验QwenPaw manifest和七个数据集；过滤未收盘K线；将K线、OI、主动买卖/CVD、Top Trader比例和资金费率按现有唯一约束upsert到Supabase；生成技术分析和交易信号；将报告结构化写入 `market_reports`；更新仓库README和SVG图表。

QwenPaw快照每15分钟上传一次，GitHub只保留最新快照；历史K线和聚合衍生品观察由GitHub Actions持续写入Supabase。采集缺失、快照过期或校验失败时必须明确标注，过期快照禁止产生新开仓信号。

## 历史胜率与概率

当前数据库表结构中没有信号生命周期/结果统计表。本次改造不创建替代胜率算法、不虚构概率，也不改变任何既有统计逻辑；报告只在存在真实历史统计记录时才应显示概率。