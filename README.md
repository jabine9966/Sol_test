# SOL 永续交易指令与概率验证系统

本仓库用于保存由 ChatGPT 协同分析生成的 Binance SOLUSDT 永续交易指令，并使用 OKX SOL-USDT-SWAP 的 1 分钟历史 K 线进行事后价格触发验证。

## 系统分工

| 模块 | 职责 |
|---|---|
| ChatGPT + Binance | 每次用户发送「重试」时获取 Binance 数据并形成市场分析 |
| TraderSpy | 技术指标、聪明钱、巨鲸及信号分析 |
| Sperax Trading Desk | 对候选交易方案进行风险审核 |
| GitHub 仓库 | 保存交易指令、状态、概率统计和报告 |
| GitHub Actions | 从 OKX 拉取历史 K 线，更新未完成指令并重新计算统计 |
| 用户轻服务器 | 定时调用 GitHub Actions 的手动/外部触发入口 |

> 统计口径：本项目第一阶段统计的是 **OKX 价格触及率**，不是 Binance 实际订单成交率。OKX 价格触及不能证明 Binance 限价单真实成交。

## 生命周期规则

1. 每条正式指令写入 `data/signals.csv`，使用唯一 `signal_id`。
2. 入场窗口为生成时间起 30 分钟。
3. 在窗口内 OKX 1m K 线触及入场价，标记 `ENTRY_PRICE_TOUCHED`。
4. 窗口完整且未触及，标记 `ENTRY_EXPIRED`。
5. 入场触及后，止盈止损观察窗口为 2 小时。
6. 触及止盈标记 `WIN`；触及止损标记 `LOSS`；两小时均未触及标记 `EXPIRED_TP_SL`。
7. 同一根 1m K 线同时触及 TP 和 SL，标记 `AMBIGUOUS`，不擅自判胜负。
8. 数据缺失或接口异常标记/保留为 `DATA_INCOMPLETE`，不当作未触发。
9. 为避免把入场所在分钟内无法确认的价格先后顺序当成结果，TP/SL 检查从入场触及 K 线的下一根 1m K 线开始。结果截止时间从入场触及 K 线时间戳起算 2 小时。

## 核心文件

| 文件 | 用途 |
|---|---|
| `data/signals.csv` | 单一交易指令总表：指令参数、入场触发、止盈止损触发及最终状态 |
| `data/statistics.json` | 自动计算的累计概率和样本数量 |
| `scripts/track_signals.py` | OKX 历史行情验证与概率统计 |
| `.github/workflows/track-signals.yml` | GitHub Actions 工作流 |
| `docs/CHATGPT_WORKFLOW.md` | ChatGPT 生成、写入指令的操作约定 |

## 触发 Actions

支持两种触发方式：

- GitHub 页面手动运行 `Track SOL signal outcomes`。
- 轻服务器使用 GitHub API 的 `workflow_dispatch` 触发该工作流。

工作流不使用 Binance API。OKX 行情接口为公开市场数据接口，不需要 API Key。

## 运行方式

本地或 Actions 环境：

```bash
python scripts/track_signals.py
```

依赖：Python 3.11+，仅使用标准库。

## 概率口径

- 入场价格触及率 = 已触及入场价的指令数 / 已完成入场判定的指令数。
- 止盈触发概率 = WIN 数 / 已完成止盈止损判定的成交候选数。
- 止损触发概率 = LOSS 数 / 已完成止盈止损判定的成交候选数。
- 2 小时未触及概率 = EXPIRED_TP_SL 数 / 已完成止盈止损判定的成交候选数。

分母排除仍在观察期、数据不完整的记录。统计同时展示样本量，避免小样本概率被误读。

## 当前初始化状态

仓库已建立空白指令总表和统计文件。没有虚构历史指令，也没有生成虚假的交易结果。首次真实指令须由 ChatGPT 完成三插件协同分析并写入总表。

## 轻服务器触发接口

轻服务器可通过 GitHub REST API 手动触发工作流：

- 方法：`POST`
- URL：`https://api.github.com/repos/jabine9966/Sol_test/actions/workflows/track-signals.yml/dispatches`
- Header：`Accept: application/vnd.github+json`
- Header：`Authorization: Bearer <你的GitHub_TOKEN>`
- Header：`X-GitHub-Api-Version: 2022-11-28`
- JSON Body：`{"ref":"main"}`

Token 应使用最小权限，至少授予该仓库 **Actions: write**。不要把 Token 写入仓库、README 或日志；放在轻服务器的环境变量/密钥管理中。成功请求通常返回 HTTP 204。

也可使用 GitHub 页面进入 Actions，选择该工作流并点击 Run workflow。

## 最近一次协同分析（2026-12-10 05:07 UTC）

**结果：本轮未生成正式交易指令。** 多周期信号没有形成足够一致的入场条件，因此不向 `data/signals.csv` 写入低质量或勉强构造的交易单。

| 维度 | 最新观察 |
|---|---|
| Binance SOLUSDT | 60.92 USDT；24h +2.507%；24h区间 59.31–63.25 |
| TraderSpy 多周期 | 15m 中性、1h 中性、4h 偏空；多周期未对齐 |
| Binance 衍生品 | OI约953.1万SOL；24h价格上涨而OI变化较小，未显示明确新增方向性仓位 |
| 主动买卖 | 最近5m taker buy/sell ratio约0.97，短线主动买卖接近平衡；此前数个窗口波动较大 |
| 多空账户 | Binance全市场账户多空比约3.11，约75.6%账户偏多；TraderSpy顶级交易者持仓多头占比约60.4% |
| 聪明钱/巨鲸 | TraderSpy Binance跟踪到26条SOL未平仓记录，但部分记录的标记价格与当前市场显著不一致，因此本轮不以其名义价值合计推断净敞口。跨交易所仓位方向也不一致，不作为单独入场依据 |
| Sperax风险审核 | 4h趋势判定为区间/中性；账户多头拥挤（约2.92:1），提示下行挤仓风险，但没有形成独立的明确交易方向 |
| 订单簿 | 最优买价约60.91，最优卖价约60.92；当前快照不代表挂单墙变化，不能据此推断持续性流动性方向 |

### 本轮决策

- 4h偏空与15m/1h中性不一致；1h一目均衡表与4h趋势也存在分歧。
- 大盘账户及顶级交易者偏多，Sperax提示多头拥挤；但聪明钱仓位快照有数据质量/跨交易所分歧问题。
- 当前价格接近短周期结构位，尚未出现足够明确、可按30分钟有效限价单执行的协同入场条件。

因此本轮不创建交易指令。交易指令总表仍为0条，概率统计样本仍为0。以上数据时间约为2026-12-10 05:07 UTC；订单簿为单次快照。
