# ChatGPT 指令生成与写入约定

每次用户发送「重试」时，ChatGPT 按以下顺序工作：

1. 通过 Binance 获取 SOLUSDT USDⓈ-M 永续合约最新行情、K 线和可用衍生品数据。
2. 通过 TraderSpy 分析多周期技术指标、聪明钱、巨鲸、衍生品定位及其数据来源/更新时间。
3. 将 Binance 原始数据与 TraderSpy 分析融合，分别评估 LONG 和 SHORT 候选机会。
4. 将候选方案交由 Sperax Trading Desk 做风险审核。Sperax 的跨交易所衍生品数据必须标明来源，不得冒充 Binance 数据。
5. 只有风险审核通过且关键数据有效时，生成正式限价单指令；否则明确报告无合格指令。
6. 每条正式指令追加到 `data/signals.csv`，不得覆盖或修改历史指令原始字段。
7. 指令必须含唯一 ID、UTC ISO 8601 生成时间、方向、入场价、TP、SL；入场截止时间为生成时间 + 30 分钟。
8. 将分析摘要、聪明钱方向、巨鲸方向、技术共振摘要和风险审核摘要写入对应字段。
9. 写入前读取现有 CSV，检查 signal_id 不重复，并保留 Actions 已更新的状态字段。
10. 若仓库文件正被 Actions 更新或发生并发冲突，先重新读取最新文件，再合并追加；不得用旧版本覆盖新状态。

## 字段规则

- `signal_source`: Binance
- `validation_source`: OKX
- `inst_id`: SOL-USDT-SWAP
- `direction`: LONG 或 SHORT
- `entry_status`: 初始为 PENDING
- `tp_status`、`sl_status`: 初始为 NOT_CHECKED
- `final_status`: 初始为 PENDING
- 时间统一使用带时区的 ISO 8601 UTC 时间，例如 `2026-12-10T05:00:00Z`。
- 价格字段只写数值，不带货币符号。
- 没有生成正式指令时，不要写入占位交易指令。

## 统计边界

仓库 Actions 只验证 OKX 价格是否触及指令价格。除非另行接入 Binance 真实订单成交回报，否则不得把 `ENTRY_PRICE_TOUCHED` 称为真实成交。
