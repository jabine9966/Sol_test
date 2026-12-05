# Binance SOLUSDT 三插件决策引擎（独立模块）

本目录是新增的 Binance USD-M SOLUSDT 决策核心，与仓库原有 OKX 研究/监控程序隔离。现阶段只提交配置、纯函数决策核心和单元测试。

## 固定规则

- 主行情：Binance USD-M SOLUSDT 永续；不允许用 OKX / Hyperliquid 价格替代。
- TraderSpy：技术指标、Binance来源衍生品和大户数据辅助；30m结构由Binance 30m K线计算。
- Sperax：仓位/风险计算辅助；返回值必须由本引擎复核。
- 权益：1,000 USDT；单笔总风险上限：10 USDT；杠杆上限：10倍。
- 净盈亏比下限：1.5；入场有效期60分钟；入场后TP/SL观察240分钟。
- 评分权重：25/25/20/15/15。评分不是胜率。
- 任何硬性风控检查缺失或失败，必须 fail-closed；多空同时通过时默认 WAIT。
- 不自动下单。

## 当前目录

- `config.json`：配置基线。
- `engine.py`：标准化输入的校验、评分、仓位成本计算和否决逻辑。
- `tests/test_engine.py`：单元测试。

## 数据适配器输入约定

上层适配器需要把 Binance、TraderSpy、Sperax 的响应转换为统一字段后再调用本模块。时间戳统一使用 Unix 毫秒。TraderSpy只允许使用明确标记为 Binance 的衍生品/持仓数据。若字段缺失、标的或周期不匹配，必须拒绝交易计划。

## 尚未实现（不可宣称已具备）

1. ChatGPT 插件的仓库侧 API 适配器和凭据管理。
2. Binance 持续行情/WebSocket与后台5分钟调度。
3. Binance官方杠杆档位、维持保证金和强平价格核验。
4. 持久化信号账本、交易账本、审计和历史统计。
5. GitHub Actions生产工作流及通知。
6. 任何形式的自动下单。

ChatGPT 对话中的插件连接不会自动传递给 GitHub Actions。要让 Actions 独立调用这些服务，必须另行实现服务端 API 适配器，并由用户在 GitHub Secrets 中配置相应凭据；不得把密钥提交到仓库。

## 本地测试

从仓库根目录运行：

```bash
python -m unittest discover -s three_plugin_engine/tests -v
```

测试只验证确定性规则，不连接交易所，不生成实盘信号。
