# SOLUSDT Options Research

面向 Binance SOLUSDT 欧式期权的证据优先研究框架。项目采用**随机手动触发**，每次运行保存真实实时数据，并尝试补齐上次成功运行以来交易所实际提供的历史数据。

> 当前阶段是数据采集与证据留存 MVP。只读行情，不包含自动下单；策略收益和套利胜率尚未启用。禁止将理论估值冒充可成交价格。

## 已落实的硬性原则

1. **不制造历史数据**：缺失的历史盘口、Bid/Ask、深度、成交或 Greeks 不得插值、推算或伪造。
2. **Mark Price 不等于成交价**：Mark Price、K线只能用于理论估值和行情研究，不能代替历史盘口。
3. **历史可执行性需要真实证据**：只有保存了对应时点的真实双边盘口及深度，才允许进入严格可执行性验证。
4. **数据缺口显式记录**：接口未返回、请求失败、盘口无效等情况写入 data_gaps，不得静默跳过。
5. **保守采集**：请求间隔、有限重试、指数退避；单个合约失败不应中断其余合约采集。
6. **仅研究 SOLUSDT**：从 Binance 期权交易规则中筛选 underlying=SOLUSDT 且 status=TRADING 的合约。
7. **只读模拟**：本项目不调用下单、转账或账户写入接口。

## 当前实现

- Binance Options REST 只读客户端：合约信息、SOL 指数、Mark Price、盘口、期权 K 线、历史成交、OI、24小时行情和行权历史接口封装。
- SQLite 数据库：运行记录、原始 API 响应、真实盘口快照、数据缺口。
- 手动触发 CLI：每次运行采集当前期权链和实时盘口。
- 历史补全：对上次成功运行时间至本次运行时间，按合约分页补充 Binance 实际返回的 1 分钟期权 K 线。
- 数据质量测试：历史证据分级、缺失/交叉盘口拒绝。

## 重要的数据边界

Binance Options REST API 提供当前盘口查询，但公开接口目录没有对应的任意历史时点盘口深度查询。因此：

- 第一次运行之前的历史盘口无法由本程序补造。
- 两次手动运行之间的历史盘口只有在系统曾经真实保存时才存在。
- 历史 K 线和历史成交不能重建当时完整的 Bid/Ask 队列。
- 历史 Mark Price / Greeks 若无交易所历史端点或本地历史快照，不得声称已补齐。
- OI 当前查询不能当作历史 OI。
- 当数据不足时，结论必须是“无法验证”，不得判定套利成立或模拟成交成功。

官方接口说明：
- [Binance Options REST API - Market Data](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-options/api/rest-api/market-data)
- [Binance Options API FAQ](https://www.binance.com/en/support/faq/detail/fe0be251ac014a8082e702f83d089e54)

## 环境要求

- Python 3.11+
- Binance 公开市场数据访问
- 历史成交接口如要求 API Key，请使用仅启用必要读取权限的 Key；不要配置提现或交易权限。

## 安装

~~~bash
git clone https://github.com/jabine9966/Sol_test.git
cd Sol_test
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -e ".[dev]"
cp .env.example .env
~~~

按需编辑 .env。不要把真实 API Key 提交到 GitHub。

## 手动运行

每次需要研究时，手动执行：

~~~bash
sol-options run
~~~

或：

~~~bash
python -m sol_options_research.cli run
~~~

数据默认保存在 data/sol_options.sqlite3。数据库、密钥和本地报告目录均已加入 .gitignore，不会提交到仓库。

## 配置

| 参数 | 默认值 | 说明 |
|---|---:|---|
| DATABASE_PATH | data/sol_options.sqlite3 | 本地证据数据库 |
| MAX_SYMBOLS_PER_RUN | 120 | 每次运行最多采集的 SOL 活跃合约数 |
| INITIAL_BACKFILL_HOURS | 24 | 首次运行回补真实期权 K 线的小时数，不回补或伪造历史盘口 |
| ORDER_BOOK_DEPTH | 20 | 当前盘口深度档位 |
| MIN_REQUEST_INTERVAL_SECONDS | 0.25 | 请求间最小等待 |
| MAX_RETRIES | 4 | 最大重试次数 |
| REQUEST_TIMEOUT_SECONDS | 15 | 请求超时 |

## 风险参数（后续模拟引擎使用）

- 模拟初始权益：1000 USDT
- 单组合最大风险：权益的 2%（初始 20 USDT）
- 方向性组合与定价套利分开统计
- 卖出期权策略必须先核实保证金、合约乘数、结算资产和交易权限；在此之前不启用卖方模拟。

## 开发路线

1. **数据采集与证据存储（当前）**：完成手动运行、实时盘口留存、历史 K 线补全、数据缺口审计。
2. **A 类方向性组合**：双买、宽跨式、垂直价差；严格区分理论估值和真实可成交成本。
3. **B 类定价偏差**：Put-Call 平价、盒式套利、跨期 IV / 垂直价差；严格套利与相对价值策略分别统计。
4. **模拟撮合与验证**：只使用当时真实保存的 Bid/Ask/深度；多腿无法完整成交时不得假定组合成交。
5. **报告与统计**：机会覆盖率、数据证据等级、净收益、胜率、最大回撤和执行失败率。

## 测试

~~~bash
pytest
~~~
