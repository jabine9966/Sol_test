# SOL 永续合约研究系统

本项目用于研究 OKX 的 SOL-USDT 永续合约，结合多个只读数据源和本地 Python 策略引擎，生成市场观察、交易信号及历史信号统计。**本项目只做研究与模拟，不会提交真实订单。**

## 一、如何运行

- 工作流文件：`.github/workflows/exchange-mcp-healthcheck.yml`
- 主程序：`scripts/run_sol_research.py`
- 运行方式：仅允许在 GitHub Actions 页面手动触发。
- 代码分支：`main`。
- 不设置定时任务，也不因代码推送自动运行。
- 每次成功运行后，程序会更新本文件下方的研究报告，并将信号状态保存到仓库。

## 二、数据源分工

| 数据源 | 用途 |
|---|---|
| OKX MCP | SOL 永续行情、5分钟/15分钟/30分钟/1小时K线、资金费率、未平仓量和订单簿；策略信号以OKX数据为准 |
| TraderSpy MCP | 辅助技术指标、AI信号、信号统计及聪明钱仓位参考 |
| Sperax Trading Desk MCP | 对SOL未来市场走势和风险进行独立复核 |
| 本地 Python 策略引擎 | 计算RSI信号、管理信号状态、使用5分钟K线验证止盈止损并统计胜率 |
| GitHub Actions | 手动启动研究程序、保存信号状态、更新本文件 |

TraderSpy 的部分指标或信号可能来自其他交易所，只作为辅助信息，不替代OKX行情。Sperax的日线回测不用于代替15分钟、30分钟信号的盘中验证。

## 三、当前策略规则

- 指标：RSI(14)，分别在OKX的15分钟和30分钟K线上计算。
- 做多条件：RSI向上穿越50或70。
- 做空条件：RSI向下穿越50或30。
- 参考入场价：触发K线的中点，即（最高价＋最低价）÷2。
- 止盈：相对参考入场价1.2%。
- 止损：相对参考入场价2.5%。
- 结果验证：使用OKX 5分钟K线；同一根5分钟K线同时触及止盈和止损时，保守按止损计算。
- 信号最长追踪4小时；超时单独统计，不计入胜率。
- 信号状态保存在 `data/signal_state.json`，供后续运行继续追踪。

## 四、首次配置

1. 打开仓库的 Settings → Secrets and variables → Actions。
2. 如需启用TraderSpy，在仓库 Secrets 中新增 `TRADERSPY_API_KEY`。
3. 将TraderSpy提供的个人MCP密钥填入该Secret。不要把密钥写进代码或README。
4. 打开 Actions，选择“SOL perpetual research (manual)”，点击“Run workflow”。

**不配置TraderSpy密钥也可以运行。** 此时TraderSpy模块会显示未启用，OKX和Sperax仍会照常尝试连接。OKX市场只读模块不需要交易API密钥；本项目不会加载账户交易功能。

## 五、报告与数据安全

- 每次成功运行后，最新研究报告会写入本README，直接打开仓库即可查看。
- 原始运行数据作为GitHub Actions Artifact保存14天，不直接粘贴到README。
- OKX MCP仅启动市场数据模块。
- 不读取账户资产，不执行下单、转账或提现。
- 报告中的信号和历史统计仅供研究，不构成收益保证。

---

<!-- SOL-REPORT:START -->
## SOL 永续合约研究报告

尚未生成修复后的报告。请在 GitHub Actions 中手动运行“SOL perpetual research (manual)”工作流；运行成功后，本区域将自动更新为中文摘要报告。
<!-- SOL-REPORT:END -->
